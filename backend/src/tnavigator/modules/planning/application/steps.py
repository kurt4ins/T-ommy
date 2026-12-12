"""Progress on steps: the person marks a step and may enter its result."""

import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from tnavigator import analytics
from tnavigator.modules.catalog import interface as catalog
from tnavigator.modules.planning.application import clock
from tnavigator.modules.planning.application.facts import opportunity_facts
from tnavigator.modules.planning.domain.errors import (
    StepAlreadyDoneError,
    StepNotFoundError,
    StepResultInvalidError,
    StepResultLockedError,
)
from tnavigator.modules.planning.domain.facts import OUTCOME_SKILL
from tnavigator.modules.planning.domain.values import StepFeedback, StepStatus
from tnavigator.modules.planning.infrastructure import repository
from tnavigator.modules.planning.infrastructure.models import StepModel
from tnavigator.modules.profile import interface as profile

RESULT_KEY = "result"
SCORE_KEY = "score"
MAX_SCORE = 100

_ENDED = (StepStatus.DONE, StepStatus.FAILED, StepStatus.SKIPPED)
_STARTED = (StepStatus.IN_PROGRESS, StepStatus.DONE)
"""Marking a step with one of these counts as acting on the route, for the "conversion to action" metric."""


def _checked_result(result: dict[str, Any] | None) -> dict[str, Any] | None:
    """``{"result": "participant" | "prize_winner" | "winner", "score": 0..100, "comment": "..."}``, all optional."""
    if result is None:
        return None
    level, score = result.get(RESULT_KEY), result.get(SCORE_KEY)
    known_level = level is None or level in {r.value for r in profile.AchievementResult}
    known_score = score is None or (isinstance(score, int) and not isinstance(score, bool) and 0 <= score <= MAX_SCORE)
    if not known_level or not known_score:
        raise StepResultInvalidError
    return result


async def _add_to_profile(session: AsyncSession, user_id: uuid.UUID, step: StepModel) -> None:
    """A finished step adds its own result to the profile: an achievement and the skills it gave."""
    level = (step.result or {}).get(RESULT_KEY) or profile.AchievementResult.PARTICIPANT.value
    skills: dict[str, int] = {}
    if step.opportunity_id is not None:
        for opportunity in await catalog.get_opportunities(session, [step.opportunity_id]):
            for outcome in opportunity_facts(opportunity).outcomes:
                if outcome.type == OUTCOME_SKILL and outcome.skill_code and outcome.earned_by(level):
                    skills[outcome.skill_code] = max(skills.get(outcome.skill_code, 0), outcome.level or 0)
    await profile.record_step_result(
        session,
        user_id,
        step_id=step.id,
        title=step.title,
        result=profile.AchievementResult(level),
        opportunity_id=step.opportunity_id,
        skill_levels=skills,
        obtained_on=clock.today(),
    )


async def set_step_status(
    session: AsyncSession,
    step_id: uuid.UUID,
    status: StepStatus,
    *,
    result: dict[str, Any] | None = None,
    actual_hours: int | None = None,
    feedback: StepFeedback | None = None,
) -> bool:
    """Marks progress. Returns ``True`` when the status or the result changed, which is worth an event.

    A finished step is never taken back and a recorded result is never replaced. Feedback and
    actual hours are saved whenever they are given, without counting as a change.
    """
    step = await repository.get_step(session, step_id, lock=True)
    if step is None:
        raise StepNotFoundError
    result = _checked_result(result)
    if actual_hours is not None and actual_hours < 0:
        raise StepResultInvalidError("Время не может быть отрицательным")
    if step.status == StepStatus.DONE and status is not StepStatus.DONE:
        raise StepAlreadyDoneError
    if result is not None and step.result is not None and result != step.result:
        raise StepResultLockedError

    previous = StepStatus(step.status)
    status_changed = previous is not status
    result_added = result is not None and step.result is None
    if status_changed:
        step.status = status
        step.completed_at = clock.now() if status in _ENDED else None
    if result_added:
        step.result = result
    if actual_hours is not None:
        step.actual_hours = actual_hours
    if feedback is not None:
        step.feedback = feedback
    await session.flush()

    changed = status_changed or result_added
    if not changed:
        return False
    owner = await repository.get_plan_owner(session, step.plan_id)
    if owner is None:
        return True
    if status is StepStatus.DONE:
        await _add_to_profile(session, owner, step)
    if status_changed:
        _report_mark(session, owner, step, previous, status)
    return True


def _report_mark(
    session: AsyncSession, owner: uuid.UUID, step: StepModel, previous: StepStatus, status: StepStatus
) -> None:
    """The person's own mark on a step: progress for the action metric, "did not work out" for feasibility."""
    properties = {"step_kind": step.kind, "status": status.value, "previous_status": previous.value}
    analytics.capture_after_commit(session, owner, analytics.STEP_MARKED, properties)
    if status in _STARTED and previous not in _STARTED:
        analytics.capture_after_commit(
            session, owner, analytics.ACTION_STARTED, {"kind": f"step_{status.value}", "step_kind": step.kind}
        )
