"""Tables owned by the profile module."""

import uuid
from datetime import date

from sqlalchemy import CheckConstraint, ForeignKey, SmallInteger, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from tnavigator.db import Base, UpdatedAtMixin, one_of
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


class ProfileModel(UpdatedAtMixin, Base):
    """Onboarding answers."""

    __tablename__ = "profiles"
    __table_args__ = (
        one_of("track", Track),
        one_of("format", StudyFormat),
        CheckConstraint("grade BETWEEN 1 AND 11", name="grade_range"),
        CheckConstraint("hours_per_week BETWEEN 0 AND 168", name="hours_per_week_range"),
        CheckConstraint("prep_budget_monthly >= 0", name="prep_budget_monthly_non_negative"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), unique=True)
    track: Mapped[str] = mapped_column(String(16))
    grade: Mapped[int] = mapped_column(SmallInteger)  # school grade or SPO year
    region: Mapped[str] = mapped_column(String(128))
    hours_per_week: Mapped[int] = mapped_column(SmallInteger)
    paid_prep: Mapped[bool]
    paid_tuition: Mapped[bool]
    prep_budget_monthly: Mapped[int | None]  # roubles
    format: Mapped[str] = mapped_column(String(16), default=StudyFormat.ANY, server_default=StudyFormat.ANY)
    ready_to_relocate: Mapped[bool | None]  # NULL: not asked yet


class SkillModel(Base):
    """Skill dictionary shared by the catalog and the profile."""

    __tablename__ = "skills"

    code: Mapped[str] = mapped_column(String(64), unique=True)
    name: Mapped[str] = mapped_column(String(255))
    domain: Mapped[str] = mapped_column(String(64))


class UserSkillModel(UpdatedAtMixin, Base):
    __tablename__ = "user_skills"
    __table_args__ = (
        UniqueConstraint("user_id", "skill_id"),
        one_of("source", SkillSource),
        CheckConstraint(f"level BETWEEN {MIN_SKILL_LEVEL} AND {MAX_SKILL_LEVEL}", name="level_range"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    skill_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("skills.id", ondelete="CASCADE"), index=True)
    level: Mapped[int] = mapped_column(SmallInteger)
    source: Mapped[str] = mapped_column(String(16))
    source_ref: Mapped[str | None] = mapped_column(String(255))


class AchievementModel(Base):
    __tablename__ = "achievements"
    __table_args__ = (one_of("result", AchievementResult),)

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    opportunity_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("opportunities.id", ondelete="SET NULL"))
    title: Mapped[str] = mapped_column(String(500))
    result: Mapped[str] = mapped_column(String(16))
    obtained_on: Mapped[date | None]
    link: Mapped[str | None] = mapped_column(Text)
    step_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("steps.id", ondelete="SET NULL"))


class ExamScoreModel(Base):
    __tablename__ = "exam_scores"
    __table_args__ = (
        one_of("kind", ExamScoreKind),
        CheckConstraint("score BETWEEN 0 AND 100", name="score_range"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    subject: Mapped[str] = mapped_column(String(64))
    score: Mapped[int] = mapped_column(SmallInteger)
    kind: Mapped[str] = mapped_column(String(16))
    taken_on: Mapped[date | None]


class FeedReactionModel(UpdatedAtMixin, Base):
    __tablename__ = "feed_reactions"
    __table_args__ = (
        UniqueConstraint("user_id", "opportunity_id"),
        one_of("reaction", Reaction),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    opportunity_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("opportunities.id", ondelete="CASCADE"), index=True)
    reaction: Mapped[str] = mapped_column(String(16))
