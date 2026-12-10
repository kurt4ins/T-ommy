"""Public interface of the profile module.

Other modules import only from this file. Every function takes the caller's
``AsyncSession`` and takes part in the caller's transaction.

Stub: the signatures are the agreed contract, the bodies arrive with the
"profile and accompaniment" work. Change a signature only together with its callers.
"""

import uuid
from dataclasses import dataclass
from datetime import date

from sqlalchemy.ext.asyncio import AsyncSession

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

__all__ = [
    "MAX_SKILL_LEVEL",
    "MIN_SKILL_LEVEL",
    "Achievement",
    "AchievementResult",
    "ExamScore",
    "ExamScoreKind",
    "Profile",
    "Reaction",
    "SkillSource",
    "StudyFormat",
    "Track",
    "ensure_skill",
    "get_achievements",
    "get_exam_scores",
    "get_feed_reactions",
    "get_profile",
    "get_skill_levels",
    "record_step_result",
]


@dataclass(frozen=True, slots=True)
class Profile:
    """Onboarding answers of a person."""

    user_id: uuid.UUID
    track: Track
    grade: int
    region: str
    hours_per_week: int
    paid_prep: bool
    paid_tuition: bool
    prep_budget_monthly: int | None
    format: StudyFormat


@dataclass(frozen=True, slots=True)
class ExamScore:
    subject: str
    score: int
    kind: ExamScoreKind
    taken_on: date | None


@dataclass(frozen=True, slots=True)
class Achievement:
    id: uuid.UUID
    title: str
    result: AchievementResult
    opportunity_id: uuid.UUID | None
    step_id: uuid.UUID | None
    obtained_on: date | None


async def get_profile(session: AsyncSession, user_id: uuid.UUID) -> Profile | None:
    """``None`` until the person has finished onboarding."""
    raise NotImplementedError


async def get_skill_levels(session: AsyncSession, user_id: uuid.UUID) -> dict[str, int]:
    """Skill code to level (0-3). A skill missing from the result is unknown and counts as 0."""
    raise NotImplementedError


async def get_exam_scores(session: AsyncSession, user_id: uuid.UUID) -> list[ExamScore]:
    """Trial, predicted and final scores are separate rows: a forecast never replaces a fact."""
    raise NotImplementedError


async def get_achievements(session: AsyncSession, user_id: uuid.UUID) -> list[Achievement]:
    raise NotImplementedError


async def get_feed_reactions(session: AsyncSession, user_id: uuid.UUID) -> dict[uuid.UUID, Reaction]:
    """Opportunity id to the person's reaction in the feed."""
    raise NotImplementedError


async def ensure_skill(session: AsyncSession, *, code: str, name: str, domain: str) -> uuid.UUID:
    """Returns the id of the skill with this code, adding it to the dictionary if needed."""
    raise NotImplementedError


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
    raise NotImplementedError
