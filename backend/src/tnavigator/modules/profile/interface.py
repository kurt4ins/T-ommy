"""Public interface of the profile module.

Other modules import only from this file. Every function takes the caller's
``AsyncSession`` and takes part in the caller's transaction.
"""

import uuid
from datetime import date

from sqlalchemy.ext.asyncio import AsyncSession

from tnavigator.modules.profile.application import onboarding
from tnavigator.modules.profile.application import skills as skill_cases
from tnavigator.modules.profile.domain.entities import Achievement, ExamScore, Profile, ProfileSnapshot
from tnavigator.modules.profile.domain.values import (
    MAX_SKILL_LEVEL,
    MIN_SKILL_LEVEL,
    AchievementResult,
    ExamScoreKind,
    Reaction,
    SkillSource,
    StudyFormat,
    Track,
)
from tnavigator.modules.profile.infrastructure import repository

__all__ = [
    "MAX_SKILL_LEVEL",
    "MIN_SKILL_LEVEL",
    "Achievement",
    "AchievementResult",
    "ExamScore",
    "ExamScoreKind",
    "Profile",
    "ProfileSnapshot",
    "Reaction",
    "SkillSource",
    "StudyFormat",
    "Track",
    "apply_step_feedback",
    "ensure_skill",
    "get_achievements",
    "get_exam_scores",
    "get_feed_reactions",
    "get_profile",
    "get_skill_levels",
    "get_snapshot",
    "list_user_ids",
    "record_step_result",
    "set_hours_per_week",
]


async def get_profile(session: AsyncSession, user_id: uuid.UUID) -> Profile | None:
    """``None`` until the person has finished onboarding."""
    row = await repository.get_profile_row(session, user_id)
    return repository.to_profile(row) if row else None


async def get_skill_levels(session: AsyncSession, user_id: uuid.UUID) -> dict[str, int]:
    """Skill code to level (0-3). A skill missing from the result is unknown and counts as 0."""
    return {skill.code: skill.level for skill in await repository.list_user_skills(session, user_id)}


async def get_exam_scores(session: AsyncSession, user_id: uuid.UUID) -> list[ExamScore]:
    """Trial, predicted and final scores are separate rows: a forecast never replaces a fact."""
    return [repository.to_exam_score(row) for row in await repository.list_exam_score_rows(session, user_id)]


async def get_achievements(session: AsyncSession, user_id: uuid.UUID) -> list[Achievement]:
    return [repository.to_achievement(row) for row in await repository.list_achievement_rows(session, user_id)]


async def get_feed_reactions(session: AsyncSession, user_id: uuid.UUID) -> dict[uuid.UUID, Reaction]:
    """Opportunity id to the person's reaction in the feed."""
    return await repository.get_feed_reactions(session, user_id)


async def get_snapshot(session: AsyncSession, user_id: uuid.UUID) -> ProfileSnapshot:
    """Everything known about the person in one object, for building a plan and for the agent."""
    return ProfileSnapshot(
        user_id=user_id,
        profile=await get_profile(session, user_id),
        skill_levels=await get_skill_levels(session, user_id),
        exam_scores=tuple(await get_exam_scores(session, user_id)),
        achievements=tuple(await get_achievements(session, user_id)),
        feed_reactions=await get_feed_reactions(session, user_id),
    )


async def list_user_ids(session: AsyncSession) -> list[uuid.UUID]:
    """Everyone who has finished onboarding. Periodic tasks walk this list."""
    return await repository.list_profile_user_ids(session)


async def ensure_skill(session: AsyncSession, *, code: str, name: str, domain: str) -> uuid.UUID:
    """Returns the id of the skill with this code, adding it to the dictionary if needed."""
    return await repository.ensure_skill(session, code=code, name=name, domain=domain)


async def record_step_result(
    session: AsyncSession,
    user_id: uuid.UUID,
    *,
    step_id: uuid.UUID,
    title: str,
    result: AchievementResult,
    opportunity_id: uuid.UUID | None = None,
    skill_levels: dict[str, int] | None = None,
    obtained_on: date | None = None,
) -> None:
    """A finished step adds its result to the profile: an achievement and the skills it gave.

    Idempotent per ``step_id``: a repeated call changes nothing.
    """
    await skill_cases.record_step_result(
        session,
        user_id,
        step_id=step_id,
        title=title,
        result=result,
        opportunity_id=opportunity_id,
        skill_levels=skill_levels,
        obtained_on=obtained_on,
    )


async def apply_step_feedback(
    session: AsyncSession,
    user_id: uuid.UUID,
    *,
    step_id: uuid.UUID,
    feedback: str,
    actual_hours: int | None = None,
    planned_hours: int | None = None,
) -> None:
    """The one tap after a step ("easy", "ok", "hard") moves the levels of the skills that step gave.

    "easy" raises them one level, "hard" lowers them one level; with "ok" the time spent against
    the estimate decides. Call it after ``record_step_result``. Safe to repeat.
    """
    await skill_cases.apply_step_feedback(
        session, user_id, step_id=step_id, feedback=feedback, actual_hours=actual_hours, planned_hours=planned_hours
    )


async def set_hours_per_week(session: AsyncSession, user_id: uuid.UUID, hours: int) -> bool:
    """Stores the hours per week a person reported outside the profile form, for example to the agent.

    Returns ``False`` when the profile already holds this number. Writes no event: the caller is
    reacting to the ``time_changed`` event that carried the number. Raises ``ProfileNotFoundError``
    before onboarding and ``InvalidHoursError`` for an unrealistic number.
    """
    return await onboarding.set_hours_per_week(session, user_id, hours)
