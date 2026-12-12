"""The calendar subscription of a person: a secret link a calendar application re-reads on its own."""

import uuid
from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession

from tnavigator.config import get_settings
from tnavigator.modules.accompaniment.domain.calendar import CalendarEntry, build_feed
from tnavigator.modules.accounts import interface as accounts
from tnavigator.modules.planning import interface as planning

# Steps the person decided against are not deadlines any more.
HIDDEN_STATUSES = frozenset({planning.StepStatus.SKIPPED, planning.StepStatus.NOT_NEEDED})
_STATUS_LABELS = {
    planning.StepStatus.PLANNED: "Запланировано",
    planning.StepStatus.IN_PROGRESS: "В работе",
    planning.StepStatus.DONE: "Сделано",
    planning.StepStatus.FAILED: "Не получилось",
}


def subscription_url(token: str) -> str:
    base = get_settings().public_base_url.rstrip("/")
    return f"{base}/api/accompaniment/calendar/{token}/plan.ics"


async def get_subscription_url(session: AsyncSession, user_id: uuid.UUID) -> str:
    return subscription_url(await accounts.get_calendar_token(session, user_id))


async def rotate_subscription_url(session: AsyncSession, user_id: uuid.UUID) -> str:
    """Issues a new link. The old one stops working at once: use it when the link leaked."""
    return subscription_url(await accounts.rotate_calendar_token(session, user_id))


async def feed_for_token(session: AsyncSession, token: str, now: datetime) -> str | None:
    """The feed of the token's owner, or ``None`` for an unknown token. A person without a plan gets an empty feed."""
    user_id = await accounts.find_user_id_by_calendar_token(session, token)
    if user_id is None:
        return None
    version = await planning.get_accepted_version(session, user_id)
    entries = [
        CalendarEntry(
            step_id=step.id,
            title=step.title,
            deadline_on=step.deadline_on,
            is_done=step.status is planning.StepStatus.DONE,
            description=_STATUS_LABELS.get(step.status, ""),
        )
        for step in (version.steps if version else ())
        if step.deadline_on is not None and step.status not in HIDDEN_STATUSES
    ]
    return build_feed(entries, now)
