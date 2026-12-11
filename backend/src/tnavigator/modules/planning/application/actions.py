"""What the person does on the site: these scenarios also tell accompaniment about the change."""

import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from tnavigator.modules.accompaniment import interface as accompaniment
from tnavigator.modules.planning.application import goals, steps
from tnavigator.modules.planning.domain.errors import StepNotFoundError
from tnavigator.modules.planning.domain.goals import NewVariant
from tnavigator.modules.planning.domain.values import StepFeedback, StepStatus
from tnavigator.modules.planning.infrastructure import repository
from tnavigator.modules.planning.infrastructure.models import GoalVariantModel, StepModel

GOAL_CHANGED = "goal_changed"
"""Event type for a change of the goal's variants. The list of event types is open."""


async def mark_step(
    session: AsyncSession,
    user_id: uuid.UUID,
    step_id: uuid.UUID,
    status: StepStatus,
    *,
    result: dict[str, Any] | None = None,
    actual_hours: int | None = None,
    feedback: StepFeedback | None = None,
) -> StepModel:
    """The person marks their own step. A change of status or result is recorded as one event."""
    step = await repository.get_step(session, step_id)
    if step is None or await repository.get_plan_owner(session, step.plan_id) != user_id:
        raise StepNotFoundError
    previous = step.status
    changed = await steps.set_step_status(
        session, step_id, status, result=result, actual_hours=actual_hours, feedback=feedback
    )
    if changed:
        # A second tap on "done" changes nothing and must not produce a second event.
        await accompaniment.record_event(
            session,
            type=accompaniment.EventType.STEP_RESULT,
            origin=accompaniment.EventOrigin.USER,
            user_id=user_id,
            opportunity_id=step.opportunity_id,
            step_id=step.id,
            payload={"status": step.status, "previous_status": previous, "result": step.result},
        )
    return step


async def _announce(session: AsyncSession, user_id: uuid.UUID, variant: GoalVariantModel, action: str) -> None:
    """A changed goal is a reason to rebuild the plan, once there is an accepted one."""
    plan = await repository.get_plan_of_goal(session, variant.goal_id)
    if plan is None or plan.accepted_version_id is None:
        return
    await accompaniment.record_event(
        session,
        type=GOAL_CHANGED,
        origin=accompaniment.EventOrigin.USER,
        user_id=user_id,
        opportunity_id=variant.opportunity_id,
        program_id=variant.program_id,
        payload={"action": action, "variant_id": str(variant.id), "plan_id": str(plan.id)},
    )


async def add_variant(session: AsyncSession, user_id: uuid.UUID, variant: NewVariant) -> GoalVariantModel:
    row = await goals.add_variant(session, user_id, variant)
    await _announce(session, user_id, row, "variant_added")
    return row


async def remove_variant(session: AsyncSession, user_id: uuid.UUID, variant_id: uuid.UUID) -> GoalVariantModel:
    row = await goals.remove_variant(session, user_id, variant_id)
    await _announce(session, user_id, row, "variant_removed")
    return row
