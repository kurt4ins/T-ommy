"""The immediate notice: when conditions change, everyone whose plan is touched hears about it at once."""

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from tnavigator.modules.accompaniment.domain.events import Event
from tnavigator.modules.accompaniment.domain.schedule import Reminder
from tnavigator.modules.accompaniment.domain.values import EventType, NotificationKind
from tnavigator.modules.accompaniment.infrastructure import repository
from tnavigator.modules.planning import interface as planning

NOTICE_TYPES = frozenset({EventType.DEADLINE_MOVED.value, EventType.RULE_CHANGED.value})


def _program_ids(event: Event) -> list[uuid.UUID]:
    """The program the event is about plus the ones the catalog lists in ``payload["program_ids"]``."""
    found = [event.program_id] if event.program_id else []
    listed = event.payload.get("program_ids")
    for raw in listed if isinstance(listed, list) else []:
        try:
            found.append(uuid.UUID(str(raw)))
        except ValueError:
            continue
    return found


async def _affected_users(session: AsyncSession, event: Event) -> set[uuid.UUID]:
    if event.user_id is not None:
        return {event.user_id}
    program_ids = _program_ids(event)
    if event.opportunity_id is None and not program_ids:
        return set()
    plan_ids = await planning.find_plan_ids_affected_by(
        session,
        opportunity_ids=[event.opportunity_id] if event.opportunity_id else (),
        program_ids=program_ids,
    )
    owners = [await planning.get_plan_owner(session, plan_id) for plan_id in plan_ids]
    return {owner for owner in owners if owner is not None}


async def queue_change_notices(session: AsyncSession, event: Event) -> None:
    """Queues one notice per affected person. Delivery follows within a minute, quiet hours permitting."""
    if event.type not in NOTICE_TYPES:
        return
    notice = Reminder(kind=NotificationKind.CHANGE, step_id=None, scheduled_at=event.created_at)
    for user_id in sorted(await _affected_users(session, event)):
        await repository.add_notifications(session, user_id, [notice], event_id=event.id)
