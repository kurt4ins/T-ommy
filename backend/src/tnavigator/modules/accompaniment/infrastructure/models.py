"""Tables owned by the accompaniment module."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import ForeignKey, Index, String, UniqueConstraint, text, true
from sqlalchemy.orm import Mapped, mapped_column

from tnavigator.db import Base, UpdatedAtMixin, one_of
from tnavigator.modules.accompaniment.domain.values import EventOrigin, ImpactResolution, NotificationKind


class EventModel(Base):
    """Anything that can trigger a rebuild of a plan."""

    __tablename__ = "events"
    __table_args__ = (
        one_of("origin", EventOrigin),
        Index("ix_events_unprocessed", "created_at", postgresql_where=text("processed_at IS NULL")),
    )

    type: Mapped[str] = mapped_column(String(32))
    origin: Mapped[str] = mapped_column(String(16))
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    opportunity_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("opportunities.id", ondelete="SET NULL"))
    program_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("programs.id", ondelete="SET NULL"))
    step_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("steps.id", ondelete="SET NULL"))
    payload: Mapped[dict[str, Any]] = mapped_column(default=dict, server_default=text("'{}'::jsonb"))
    processed_at: Mapped[datetime | None]


class EventImpactModel(Base):
    """Which plans an event touched and how it ended."""

    __tablename__ = "event_impacts"
    __table_args__ = (
        UniqueConstraint("event_id", "plan_id"),
        one_of("resolution", ImpactResolution),
    )

    event_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("events.id", ondelete="CASCADE"))
    plan_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("plans.id", ondelete="CASCADE"), index=True)
    resolution: Mapped[str] = mapped_column(String(16))
    plan_version_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("plan_versions.id", ondelete="SET NULL"))


class NotificationModel(UpdatedAtMixin, Base):
    """The reminder queue. The unique constraint prevents duplicates."""

    __tablename__ = "notifications"
    __table_args__ = (
        # NULLS NOT DISTINCT: a digest has no step, and must still be unique per moment.
        UniqueConstraint("user_id", "kind", "step_id", "scheduled_at", postgresql_nulls_not_distinct=True),
        one_of("kind", NotificationKind),
        Index("ix_notifications_due", "scheduled_at", postgresql_where=text("sent_at IS NULL")),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(16))
    step_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("steps.id", ondelete="CASCADE"))
    event_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("events.id", ondelete="SET NULL"))
    channel: Mapped[str] = mapped_column(String(16), default="telegram", server_default="telegram")
    scheduled_at: Mapped[datetime]
    sent_at: Mapped[datetime | None]
    status: Mapped[str] = mapped_column(String(16), default="pending", server_default="pending")


class NotificationSettingsModel(UpdatedAtMixin, Base):
    __tablename__ = "notification_settings"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), unique=True)
    deadline_reminders: Mapped[bool] = mapped_column(default=True, server_default=true())
    weekly_digest: Mapped[bool] = mapped_column(default=True, server_default=true())
    # For example {"from": "22:00", "to": "08:00"}; NULL means no quiet hours.
    quiet_hours: Mapped[dict[str, Any] | None]


class OutboxModel(Base):
    """Events that must not be lost, written before they go to the task queue."""

    __tablename__ = "outbox"
    __table_args__ = (Index("ix_outbox_undispatched", "created_at", postgresql_where=text("dispatched_at IS NULL")),)

    topic: Mapped[str] = mapped_column(String(64))
    payload: Mapped[dict[str, Any]]
    dispatched_at: Mapped[datetime | None]
