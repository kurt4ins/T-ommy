"""Public interface of the planning module.

Other modules import only from this file. Every function takes the caller's
``AsyncSession`` and takes part in the caller's transaction.

Stub: the signatures are the agreed contract, the bodies arrive with the
"planning" work. Change a signature only together with its callers.
"""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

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

__all__ = [
    "EdgeReason",
    "Feasibility",
    "Goal",
    "GoalStatus",
    "GoalType",
    "GoalVariant",
    "PlanStep",
    "PlanVersion",
    "PlanVersionStatus",
    "StepEdge",
    "StepFeedback",
    "StepStatus",
    "Strategy",
    "find_plan_ids_affected_by",
    "get_accepted_version",
    "get_active_goal",
    "get_plan_owner",
    "get_step",
    "get_version",
    "set_step_status",
]


@dataclass(frozen=True, slots=True)
class GoalVariant:
    """A university program or a specific internship: exactly one of the two ids is set."""

    id: uuid.UUID
    program_id: uuid.UUID | None
    opportunity_id: uuid.UUID | None
    funding: Funding | None
    priority: int
    status: str


@dataclass(frozen=True, slots=True)
class Goal:
    id: uuid.UUID
    user_id: uuid.UUID
    type: GoalType
    title: str
    status: GoalStatus
    target_date: date | None
    variants: tuple[GoalVariant, ...]


@dataclass(frozen=True, slots=True)
class PlanStep:
    """A step together with its schedule in one version of the plan."""

    id: uuid.UUID
    plan_id: uuid.UUID
    opportunity_id: uuid.UUID | None
    kind: str
    title: str
    status: StepStatus
    week_start: date
    week_end: date
    deadline_on: date | None
    hours_planned: int
    priority: int
    serves_variant_ids: tuple[uuid.UUID, ...]
    """Goal variants the step works for. More than one makes it a shared node."""


@dataclass(frozen=True, slots=True)
class StepEdge:
    from_step_id: uuid.UUID
    to_step_id: uuid.UUID
    reason: EdgeReason


@dataclass(frozen=True, slots=True)
class PlanVersion:
    id: uuid.UUID
    plan_id: uuid.UUID
    goal_id: uuid.UUID
    number: int
    strategy: Strategy
    status: PlanVersionStatus
    feasibility: Feasibility
    summary: str | None
    metrics: dict[str, Any] | None
    steps: tuple[PlanStep, ...]
    edges: tuple[StepEdge, ...]


async def get_active_goal(session: AsyncSession, user_id: uuid.UUID) -> Goal | None:
    """A person has at most one active goal."""
    raise NotImplementedError


async def get_accepted_version(session: AsyncSession, user_id: uuid.UUID) -> PlanVersion | None:
    """The accepted version of the plan of the person's active goal."""
    raise NotImplementedError


async def get_version(session: AsyncSession, plan_version_id: uuid.UUID) -> PlanVersion | None:
    raise NotImplementedError


async def get_step(session: AsyncSession, step_id: uuid.UUID) -> PlanStep | None:
    """The step with its schedule in the accepted version of its plan."""
    raise NotImplementedError


async def get_plan_owner(session: AsyncSession, plan_id: uuid.UUID) -> uuid.UUID | None:
    """The user the plan belongs to."""
    raise NotImplementedError


async def find_plan_ids_affected_by(
    session: AsyncSession,
    *,
    opportunity_ids: Sequence[uuid.UUID] = (),
    program_ids: Sequence[uuid.UUID] = (),
) -> list[uuid.UUID]:
    """Plans of active goals whose accepted version uses any of these opportunities or programs."""
    raise NotImplementedError


async def set_step_status(
    session: AsyncSession,
    step_id: uuid.UUID,
    status: StepStatus,
    *,
    result: dict[str, Any] | None = None,
    actual_hours: int | None = None,
    feedback: StepFeedback | None = None,
) -> bool:
    """Marks progress on a step. Returns ``False`` when nothing changed.

    Marking an already finished step again (a second tap on "done" in the bot)
    changes nothing and must not produce a second event.
    """
    raise NotImplementedError
