"""Queries over the accompaniment tables."""

import uuid
from collections.abc import Iterable, Sequence
from datetime import datetime
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from tnavigator.modules.accompaniment.domain.events import Event
from tnavigator.modules.accompaniment.domain.schedule import Reminder
from tnavigator.modules.accompaniment.domain.values import (
    OUTBOX_TOPIC_EVENT,
    EventType,
    NotificationKind,
    NotificationStatus,
)
from tnavigator.modules.accompaniment.infrastructure.models import (
    EventImpactModel,
    EventModel,
    NotificationModel,
    NotificationSettingsModel,
    OutboxModel,
)


def to_event(row: EventModel) -> Event:
    return Event(
        id=row.id,
        type=row.type,
        origin=row.origin,
        user_id=row.user_id,
        opportunity_id=row.opportunity_id,
        program_id=row.program_id,
        step_id=row.step_id,
        payload=row.payload,
        created_at=row.created_at,
        processed_at=row.processed_at,
    )


# Events and the outbox


async def add_event_with_outbox(
    session: AsyncSession,
    *,
    type_: str,
    origin: str,
    user_id: uuid.UUID | None,
    opportunity_id: uuid.UUID | None,
    program_id: uuid.UUID | None,
    step_id: uuid.UUID | None,
    payload: dict[str, Any],
) -> EventModel:
    event = EventModel(
        type=type_,
        origin=origin,
        user_id=user_id,
        opportunity_id=opportunity_id,
        program_id=program_id,
        step_id=step_id,
        payload=payload,
    )
    session.add(event)
    await session.flush()
    session.add(OutboxModel(topic=OUTBOX_TOPIC_EVENT, payload={"event_id": str(event.id)}))
    await session.flush()
    return event


async def get_event_row(session: AsyncSession, event_id: uuid.UUID, *, lock: bool = False) -> EventModel | None:
    statement = select(EventModel).where(EventModel.id == event_id)
    if lock:
        statement = statement.with_for_update()
    return await session.scalar(statement)


async def list_event_rows(session: AsyncSession, *, limit: int) -> list[EventModel]:
    return list(
        await session.scalars(select(EventModel).order_by(EventModel.created_at.desc(), EventModel.id).limit(limit))
    )


# What an event did to the plans it touched


async def get_impact(session: AsyncSession, event_id: uuid.UUID, plan_id: uuid.UUID) -> EventImpactModel | None:
    return await session.scalar(
        select(EventImpactModel).where(EventImpactModel.event_id == event_id, EventImpactModel.plan_id == plan_id)
    )


async def add_impact(
    session: AsyncSession,
    *,
    event_id: uuid.UUID,
    plan_id: uuid.UUID,
    resolution: str,
    plan_version_id: uuid.UUID | None,
) -> EventImpactModel:
    impact = EventImpactModel(
        event_id=event_id, plan_id=plan_id, resolution=resolution, plan_version_id=plan_version_id
    )
    session.add(impact)
    await session.flush()
    return impact


async def list_impacts(session: AsyncSession, event_ids: Sequence[uuid.UUID]) -> list[EventImpactModel]:
    if not event_ids:
        return []
    return list(
        await session.scalars(
            select(EventImpactModel)
            .where(EventImpactModel.event_id.in_(event_ids))
            .order_by(EventImpactModel.created_at, EventImpactModel.id)
        )
    )


async def list_plan_changes(
    session: AsyncSession, plan_id: uuid.UUID, *, limit: int
) -> list[tuple[EventImpactModel, EventModel]]:
    """What happened to one plan, newest first: each impact with its event."""
    rows = await session.execute(
        select(EventImpactModel, EventModel)
        .join(EventModel, EventModel.id == EventImpactModel.event_id)
        .where(EventImpactModel.plan_id == plan_id)
        .order_by(EventModel.created_at.desc(), EventImpactModel.id)
        .limit(limit)
    )
    return [(impact, event) for impact, event in rows.all()]


async def missed_deadline_reported(session: AsyncSession, step_id: uuid.UUID, deadline_on: str) -> bool:
    """Whether this step's miss of this very deadline is already recorded. A moved deadline can be missed again."""
    found = await session.scalar(
        select(EventModel.id)
        .where(
            EventModel.type == EventType.DEADLINE_MISSED.value,
            EventModel.step_id == step_id,
            EventModel.payload["deadline_on"].astext == deadline_on,
        )
        .limit(1)
    )
    return found is not None


async def take_undispatched_outbox(session: AsyncSession, *, limit: int) -> list[OutboxModel]:
    """Locks the rows and skips the ones another dispatcher holds, so two dispatchers never send one row twice."""
    return list(
        await session.scalars(
            select(OutboxModel)
            .where(OutboxModel.dispatched_at.is_(None))
            .order_by(OutboxModel.created_at)
            .limit(limit)
            .with_for_update(skip_locked=True)
        )
    )


async def take_stuck_event_outbox(
    session: AsyncSession, *, dispatched_before: datetime, created_after: datetime, limit: int
) -> list[OutboxModel]:
    """Outbox rows sent to the queue a while ago whose event is still unprocessed: the task was lost or failed."""
    return list(
        await session.scalars(
            select(OutboxModel)
            .join(EventModel, text("events.id = (outbox.payload ->> 'event_id')::uuid"))
            .where(
                OutboxModel.topic == OUTBOX_TOPIC_EVENT,
                OutboxModel.dispatched_at < dispatched_before,
                OutboxModel.created_at > created_after,
                EventModel.processed_at.is_(None),
            )
            .order_by(OutboxModel.created_at)
            .limit(limit)
            .with_for_update(of=OutboxModel, skip_locked=True)
        )
    )


# Notification settings


async def get_settings_row(session: AsyncSession, user_id: uuid.UUID) -> NotificationSettingsModel | None:
    return await session.scalar(select(NotificationSettingsModel).where(NotificationSettingsModel.user_id == user_id))


# Notifications


async def add_notifications(
    session: AsyncSession, user_id: uuid.UUID, reminders: Iterable[Reminder], *, event_id: uuid.UUID | None = None
) -> int:
    """Queues the messages that are not queued yet. The unique key makes a repeat a no-op."""
    values = [
        {
            "user_id": user_id,
            "kind": reminder.kind.value,
            "step_id": reminder.step_id,
            "event_id": event_id,
            "scheduled_at": reminder.scheduled_at,
        }
        for reminder in reminders
    ]
    if not values:
        return 0
    result = await session.execute(
        insert(NotificationModel).values(values).on_conflict_do_nothing().returning(NotificationModel.id)
    )
    return len(result.all())


async def cancel_pending_except(
    session: AsyncSession, user_id: uuid.UUID, kinds: Sequence[NotificationKind], keep: Iterable[Reminder]
) -> None:
    """Cancels queued messages of these kinds that are no longer due: the step is closed or its deadline moved."""
    kept = {(reminder.kind.value, reminder.step_id, reminder.scheduled_at) for reminder in keep}
    rows = await session.scalars(
        select(NotificationModel)
        .where(
            NotificationModel.user_id == user_id,
            NotificationModel.status == NotificationStatus.PENDING.value,
            NotificationModel.kind.in_([kind.value for kind in kinds]),
        )
        .with_for_update(skip_locked=True)
    )
    for row in rows:
        if (row.kind, row.step_id, row.scheduled_at) not in kept:
            row.status = NotificationStatus.CANCELLED.value


async def list_due_notification_ids(session: AsyncSession, now: datetime, *, limit: int) -> list[uuid.UUID]:
    return list(
        await session.scalars(
            select(NotificationModel.id)
            .where(
                NotificationModel.status == NotificationStatus.PENDING.value,
                NotificationModel.sent_at.is_(None),
                NotificationModel.scheduled_at <= now,
            )
            .order_by(NotificationModel.scheduled_at)
            .limit(limit)
        )
    )


async def take_pending_notification(session: AsyncSession, notification_id: uuid.UUID) -> NotificationModel | None:
    """Locks the row for the time of sending. ``None`` when it is gone, handled, or held by another worker."""
    return await session.scalar(
        select(NotificationModel)
        .where(NotificationModel.id == notification_id, NotificationModel.status == NotificationStatus.PENDING.value)
        .with_for_update(skip_locked=True)
    )
