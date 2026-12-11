"""Public interface of the accompaniment module.

Other modules import only from this file. Every function takes the caller's
``AsyncSession`` and takes part in the caller's transaction.

The module reads planning, profile and accounts, and those report events here, so this file
imports only its own ``domain`` on load and reaches for the rest inside the functions.
"""

import uuid
from collections.abc import Awaitable, Callable
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from tnavigator.modules.accompaniment.domain.events import Event
from tnavigator.modules.accompaniment.domain.values import (
    EventOrigin,
    EventType,
    ImpactResolution,
    NotificationKind,
)

__all__ = [
    "Event",
    "EventHandler",
    "EventOrigin",
    "EventType",
    "ImpactResolution",
    "NotificationKind",
    "record_event",
    "register_event_handler",
]

type EventHandler = Callable[[AsyncSession, Event], Awaitable[None]]


async def record_event(
    session: AsyncSession,
    *,
    type: EventType | str,  # noqa: A002 - mirrors the column name
    origin: EventOrigin,
    user_id: uuid.UUID | None = None,
    opportunity_id: uuid.UUID | None = None,
    program_id: uuid.UUID | None = None,
    step_id: uuid.UUID | None = None,
    payload: dict[str, Any] | None = None,
) -> uuid.UUID:
    """Records something that may trigger a rebuild of plans and returns the event id.

    The event is written together with an outbox row in the caller's transaction,
    so it is processed if and only if the caller commits.

    For ``deadline_moved`` and ``rule_changed`` the people whose plans are touched get a Telegram
    notice at once: the owner named by ``user_id``, or else the owners of plans using ``opportunity_id``,
    ``program_id`` or any of ``payload["program_ids"]``. The notice quotes ``payload["summary"]``
    (one line in Russian) or, without it, ``payload["title"]``.
    """
    from tnavigator.modules.accompaniment.application import events  # noqa: PLC0415

    return await events.record_event(
        session,
        type=str(type),
        origin=origin,
        user_id=user_id,
        opportunity_id=opportunity_id,
        program_id=program_id,
        step_id=step_id,
        payload=payload,
    )


def register_event_handler(handler: EventHandler) -> None:
    """Adds a reaction that runs once for every recorded event, in the worker.

    The handler gets a session and the event. Its database writes are committed together with the
    mark that the event is processed, or not at all; a failed event is retried for a day.
    Register at import time of a file loaded by ``tnavigator.worker``.
    """
    from tnavigator.modules.accompaniment.application import events  # noqa: PLC0415

    events.register_event_handler(handler)
