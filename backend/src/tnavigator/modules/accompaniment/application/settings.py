"""Notification settings of a person: what to send and when to stay silent."""

import uuid
from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from tnavigator.modules.accompaniment.domain.quiet_hours import DEFAULT_QUIET_HOURS, QuietHours, from_json
from tnavigator.modules.accompaniment.infrastructure import repository
from tnavigator.modules.accompaniment.infrastructure.models import NotificationSettingsModel


@dataclass(frozen=True, slots=True)
class NotificationSettings:
    deadline_reminders: bool = True
    weekly_digest: bool = True
    quiet_hours: QuietHours | None = DEFAULT_QUIET_HOURS


def _to_settings(row: NotificationSettingsModel) -> NotificationSettings:
    return NotificationSettings(
        deadline_reminders=row.deadline_reminders,
        weekly_digest=row.weekly_digest,
        quiet_hours=from_json(row.quiet_hours),
    )


async def get_settings(session: AsyncSession, user_id: uuid.UUID) -> NotificationSettings:
    """Defaults apply until the person saves their own: everything on, silence from 22:00 to 08:00."""
    row = await repository.get_settings_row(session, user_id)
    return _to_settings(row) if row else NotificationSettings()


async def save_settings(
    session: AsyncSession, user_id: uuid.UUID, settings: NotificationSettings
) -> NotificationSettings:
    row = await repository.get_settings_row(session, user_id)
    if row is None:
        row = NotificationSettingsModel(user_id=user_id)
        session.add(row)
    row.deadline_reminders = settings.deadline_reminders
    row.weekly_digest = settings.weekly_digest
    row.quiet_hours = dict(settings.quiet_hours.as_json()) if settings.quiet_hours else None
    await session.flush()
    return _to_settings(row)
