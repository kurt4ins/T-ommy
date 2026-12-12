"""Tables owned by the planning module."""

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import CheckConstraint, ForeignKey, Index, SmallInteger, String, Text, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from tnavigator.db import Base, UpdatedAtMixin, one_of
from tnavigator.modules.catalog.interface import Funding
from tnavigator.modules.planning.domain.values import (
    EdgeReason,
    Feasibility,
    GoalStatus,
    GoalType,
    PlanVersionStatus,
    StepFeedback,
    StepStatus,
    Strategy,
)


class GoalModel(UpdatedAtMixin, Base):
    __tablename__ = "goals"
    __table_args__ = (
        one_of("type", GoalType),
        one_of("status", GoalStatus),
        # A person has at most one active goal.
        Index(
            "uq_goals_user_id_active",
            "user_id",
            unique=True,
            postgresql_where=text(f"status = '{GoalStatus.ACTIVE}'"),
        ),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    type: Mapped[str] = mapped_column(String(16))
    title: Mapped[str] = mapped_column(String(500))
    status: Mapped[str] = mapped_column(String(16), default=GoalStatus.ACTIVE, server_default=GoalStatus.ACTIVE)
    target_date: Mapped[date | None]


class GoalVariantModel(UpdatedAtMixin, Base):
    """A variant inside a goal: a university program or a specific internship."""

    __tablename__ = "goal_variants"
    __table_args__ = (
        one_of("funding", Funding),
        CheckConstraint("num_nonnulls(program_id, opportunity_id) = 1", name="exactly_one_target"),
    )

    goal_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("goals.id", ondelete="CASCADE"), index=True)
    program_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("programs.id", ondelete="RESTRICT"), index=True)
    opportunity_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("opportunities.id", ondelete="RESTRICT"), index=True
    )
    funding: Mapped[str | None] = mapped_column(String(16))
    priority: Mapped[int] = mapped_column(SmallInteger)
    status: Mapped[str] = mapped_column(String(16), default="active", server_default="active")


class PlanModel(UpdatedAtMixin, Base):
    """The plan of a goal and a pointer to its accepted version."""

    __tablename__ = "plans"

    goal_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("goals.id", ondelete="CASCADE"), unique=True)
    accepted_version_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("plan_versions.id", ondelete="SET NULL", use_alter=True)
    )


class PlanVersionModel(UpdatedAtMixin, Base):
    """Several ``proposed`` versions are strategies to compare; a new version after an event is a rebuild."""

    __tablename__ = "plan_versions"
    __table_args__ = (
        UniqueConstraint("plan_id", "number"),
        one_of("strategy", Strategy),
        one_of("status", PlanVersionStatus),
        one_of("feasibility", Feasibility),
    )

    plan_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("plans.id", ondelete="CASCADE"))
    number: Mapped[int]
    strategy: Mapped[str] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(
        String(16), default=PlanVersionStatus.PROPOSED, server_default=PlanVersionStatus.PROPOSED
    )
    feasibility: Mapped[str] = mapped_column(
        String(16), default=Feasibility.CONFIRMED, server_default=Feasibility.CONFIRMED
    )
    trigger_event_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("events.id", ondelete="SET NULL", use_alter=True)
    )
    summary: Mapped[str | None] = mapped_column(Text)
    diff: Mapped[dict[str, Any] | None]
    # Hours per week, money, share of shared steps, list of unconfirmed facts.
    metrics: Mapped[dict[str, Any] | None]
    agent_run_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("agent_runs.id", ondelete="SET NULL", use_alter=True)
    )


class StepModel(UpdatedAtMixin, Base):
    """A step belongs to the plan, not to a version, so finished work survives every rebuild."""

    __tablename__ = "steps"
    __table_args__ = (
        one_of("status", StepStatus),
        one_of("feedback", StepFeedback),
        CheckConstraint("actual_hours >= 0", name="actual_hours_non_negative"),
    )

    plan_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("plans.id", ondelete="CASCADE"), index=True)
    opportunity_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("opportunities.id", ondelete="SET NULL"), index=True
    )
    kind: Mapped[str] = mapped_column(String(32))
    title: Mapped[str] = mapped_column(String(500))
    status: Mapped[str] = mapped_column(String(16), default=StepStatus.PLANNED, server_default=StepStatus.PLANNED)
    result: Mapped[dict[str, Any] | None]
    completed_at: Mapped[datetime | None]
    actual_hours: Mapped[int | None]
    feedback: Mapped[str | None] = mapped_column(String(16))


class PlanVersionStepModel(Base):
    """The schedule of a step in a particular version."""

    __tablename__ = "plan_version_steps"
    __table_args__ = (
        UniqueConstraint("plan_version_id", "step_id"),
        CheckConstraint("week_end >= week_start", name="week_order"),
        CheckConstraint("hours_planned >= 0", name="hours_planned_non_negative"),
    )

    plan_version_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("plan_versions.id", ondelete="CASCADE"))
    step_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("steps.id", ondelete="CASCADE"), index=True)
    week_start: Mapped[date]
    week_end: Mapped[date]
    deadline_on: Mapped[date | None]
    hours_planned: Mapped[int]
    priority: Mapped[int] = mapped_column(default=0, server_default=text("0"))
    serves_variants_count: Mapped[int] = mapped_column(default=0, server_default=text("0"))


class StepEdgeModel(Base):
    """Graph edges: what goes before what."""

    __tablename__ = "step_edges"
    __table_args__ = (
        UniqueConstraint("plan_version_id", "from_step_id", "to_step_id"),
        one_of("reason", EdgeReason),
        CheckConstraint("from_step_id <> to_step_id", name="no_self_loop"),
    )

    plan_version_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("plan_versions.id", ondelete="CASCADE"))
    from_step_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("steps.id", ondelete="CASCADE"))
    to_step_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("steps.id", ondelete="CASCADE"))
    reason: Mapped[str] = mapped_column(String(16))


class StepVariantLinkModel(Base):
    """Which variant a step serves and through which outcome. Shared nodes are computed from here."""

    __tablename__ = "step_variant_links"

    plan_version_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("plan_versions.id", ondelete="CASCADE"), index=True)
    step_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("steps.id", ondelete="CASCADE"), index=True)
    goal_variant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("goal_variants.id", ondelete="CASCADE"), index=True)
    outcome_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("opportunity_outcomes.id", ondelete="SET NULL"))
