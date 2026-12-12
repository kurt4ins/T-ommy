"""What the profile module tells the rest of the system about a person."""

import uuid
from dataclasses import dataclass
from datetime import date

from tnavigator.modules.profile.domain.values import (
    AchievementResult,
    ExamScoreKind,
    Reaction,
    SkillSource,
    StudyFormat,
    Track,
)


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
    ready_to_relocate: bool | None = None
    """Ready to study or work in another city. ``None``: the question was not answered yet."""


@dataclass(frozen=True, slots=True)
class ExamScore:
    subject: str
    score: int
    kind: ExamScoreKind
    taken_on: date | None


@dataclass(frozen=True, slots=True)
class StoredExamScore:
    """An exam score with its id, for the person's own list where a row can be removed."""

    id: uuid.UUID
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


@dataclass(frozen=True, slots=True)
class Benefit:
    """An admission benefit an achievement gives, as the catalog describes it."""

    type: str
    program_id: uuid.UUID | None
    subject: str | None
    points: int | None
    confirm_min_score: int | None


@dataclass(frozen=True, slots=True)
class AchievementDetails:
    """An achievement as the person sees it: with the link and the benefits it brings."""

    achievement: Achievement
    link: str | None
    benefits: tuple[Benefit, ...]


@dataclass(frozen=True, slots=True)
class UserSkill:
    code: str
    name: str
    domain: str
    level: int
    source: SkillSource
    source_ref: str | None


@dataclass(frozen=True, slots=True)
class ProfileSnapshot:
    """Everything planning and the agent need to know about a person, read in one go."""

    user_id: uuid.UUID
    profile: Profile | None
    """``None`` until onboarding is finished: plans are then built from the beginner level."""
    skill_levels: dict[str, int]
    exam_scores: tuple[ExamScore, ...]
    achievements: tuple[Achievement, ...]
    feed_reactions: dict[uuid.UUID, Reaction]
