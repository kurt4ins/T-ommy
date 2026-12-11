"""Recording events and processing each of them exactly once.

An event is written together with an outbox row in the transaction of whoever reports it.
A periodic task moves outbox rows to the task queue, and the queue calls ``process_event``.
The queue may deliver a task twice, so processing is guarded by ``events.processed_at``.
"""

import uuid
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from tnavigator.modules.accompaniment.application import notices
from tnavigator.modules.accompaniment.domain.events import Event, clean_event_type
from tnavigator.modules.accompaniment.domain.values import EventOrigin
from tnavigator.modules.accompaniment.infrastructure import repository

type EventHandler = Callable[[AsyncSession, Event], Awaitable[None]]
type OutboxSender = Callable[[str, dict[str, Any]], Awaitable[None]]

# A task that did not finish in this time is sent to the queue again.
RETRY_AFTER = timedelta(minutes=5)
# After this an unprocessed event is left for a person to look at instead of being retried forever.
GIVE_UP_AFTER = timedelta(days=1)
DISPATCH_BATCH = 200

_extra_handlers: list[EventHandler] = []


def register_event_handler(handler: EventHandler) -> None:
    """Adds a reaction to every event, for example the rebuild of affected plans.

    The handler runs inside the transaction that marks the event processed: its database
    writes are applied together with the mark or not at all, so it runs once per event.
    Anything it does outside the database must tolerate a repeat.
    """
    if handler not in _extra_handlers:
        _extra_handlers.append(handler)


def unregister_event_handler(handler: EventHandler) -> None:
    if handler in _extra_handlers:
        _extra_handlers.remove(handler)


async def record_event(
    session: AsyncSession,
    *,
    type: str,  # noqa: A002 - mirrors the column name
    origin: EventOrigin,
    user_id: uuid.UUID | None = None,
    opportunity_id: uuid.UUID | None = None,
    program_id: uuid.UUID | None = None,
    step_id: uuid.UUID | None = None,
    payload: dict[str, Any] | None = None,
) -> uuid.UUID:
    row = await repository.add_event_with_outbox(
        session,
        type_=clean_event_type(type),
        origin=EventOrigin(origin).value,
        user_id=user_id,
        opportunity_id=opportunity_id,
        program_id=program_id,
        step_id=step_id,
        payload=payload or {},
    )
    return row.id


async def dispatch_outbox(session: AsyncSession, send: OutboxSender, now: datetime) -> int:
    """Hands new outbox rows to the queue, and again the ones whose event got stuck. Returns how many were sent.

    A row is marked dispatched in the same transaction, so a crash before commit sends it
    again later: delivery is at least once, and ``process_event`` makes the repeat harmless.
    """
    rows = await repository.take_undispatched_outbox(session, limit=DISPATCH_BATCH)
    rows += await repository.take_stuck_event_outbox(
        session, dispatched_before=now - RETRY_AFTER, created_after=now - GIVE_UP_AFTER, limit=DISPATCH_BATCH
    )
    for row in rows:
        await send(row.topic, row.payload)
        row.dispatched_at = now
    await session.flush()
    return len(rows)


async def process_event(session: AsyncSession, event_id: uuid.UUID, now: datetime) -> bool:
    """Runs the reactions to an event. Returns ``False`` when it was already processed or does not exist."""
    row = await repository.get_event_row(session, event_id, lock=True)
    if row is None or row.processed_at is not None:
        return False
    event = repository.to_event(row)
    for handler in (notices.queue_change_notices, *_extra_handlers):
        await handler(session, event)
    row.processed_at = now
    await session.flush()
    return True


async def get_event(session: AsyncSession, event_id: uuid.UUID) -> Event | None:
    row = await repository.get_event_row(session, event_id)
    return repository.to_event(row) if row else None


async def list_events(session: AsyncSession, *, limit: int = 50) -> list[Event]:
    return [repository.to_event(row) for row in await repository.list_event_rows(session, limit=limit)]
