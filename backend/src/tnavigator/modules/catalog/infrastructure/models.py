"""Tables owned by the catalog module."""

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import CheckConstraint, ForeignKey, SmallInteger, String, Text, UniqueConstraint, false, text, true
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from tnavigator.db import Base, UpdatedAtMixin, one_of
from tnavigator.modules.catalog.domain.values import (
    ExamKind,
    Funding,
    OpportunityKind,
    OpportunityStatus,
    OrganizationKind,
    OutcomeCondition,
    OutcomeType,
    RequirementType,
    VersionStatus,
)


class OrganizationModel(UpdatedAtMixin, Base):
    """Universities, employers, platforms."""

    __tablename__ = "organizations"
    __table_args__ = (one_of("kind", OrganizationKind),)

    name: Mapped[str] = mapped_column(String(255))
    kind: Mapped[str] = mapped_column(String(16))
    site_url: Mapped[str | None] = mapped_column(Text)
    # Colloquial names ("вышка", "бауманка") for the chat panel.
    aliases: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list, server_default=text("'{}'"))


class SourceModel(UpdatedAtMixin, Base):
    """Pages the crawler visits."""

    __tablename__ = "sources"
    __table_args__ = (CheckConstraint("crawl_interval_hours > 0", name="crawl_interval_hours_positive"),)

    organization_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    url: Mapped[str] = mapped_column(Text, unique=True)
    kind: Mapped[str] = mapped_column(String(32))
    crawl_interval_hours: Mapped[int] = mapped_column(default=24, server_default=text("24"))
    last_crawled_at: Mapped[datetime | None]
    last_status: Mapped[str | None] = mapped_column(String(32))
    content_hash: Mapped[str | None] = mapped_column(String(64))


class ProgramModel(UpdatedAtMixin, Base):
    """University programs: the variants of an admission goal."""

    __tablename__ = "programs"
    __table_args__ = (
        CheckConstraint("tuition_price >= 0", name="tuition_price_non_negative"),
        CheckConstraint("max_total_score > 0", name="max_total_score_positive"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(500))
    code: Mapped[str | None] = mapped_column(String(32))
    level: Mapped[str] = mapped_column(String(32))
    tuition_price: Mapped[int | None]  # roubles per year
    max_total_score: Mapped[int | None]  # scale of the program: 300, 400 or 500
    is_active: Mapped[bool] = mapped_column(default=True, server_default=true())


class ProgramAdmissionStatModel(UpdatedAtMixin, Base):
    """Passing scores of previous years."""

    __tablename__ = "program_admission_stats"
    __table_args__ = (
        UniqueConstraint("program_id", "year", "funding"),
        one_of("funding", Funding),
    )

    program_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("programs.id", ondelete="CASCADE"))
    year: Mapped[int] = mapped_column(SmallInteger)
    funding: Mapped[str] = mapped_column(String(16))
    passing_score: Mapped[int | None]
    places: Mapped[int | None]


class ProgramExamRequirementModel(UpdatedAtMixin, Base):
    """Required exams and minimum scores.

    Rows of one program and year sharing a ``choice_group`` number are alternatives:
    one subject of the group is taken.
    """

    __tablename__ = "program_exam_requirements"
    __table_args__ = (
        UniqueConstraint("program_id", "year", "subject", "exam_kind"),
        one_of("exam_kind", ExamKind),
    )

    program_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("programs.id", ondelete="CASCADE"))
    year: Mapped[int] = mapped_column(SmallInteger)
    subject: Mapped[str] = mapped_column(String(64))
    exam_kind: Mapped[str] = mapped_column(String(16), default=ExamKind.EGE, server_default=ExamKind.EGE)
    min_score: Mapped[int | None] = mapped_column(SmallInteger)
    choice_group: Mapped[int | None] = mapped_column(SmallInteger)


class OpportunityModel(UpdatedAtMixin, Base):
    """Anything that can become a step of a plan."""

    __tablename__ = "opportunities"
    __table_args__ = (
        one_of("kind", OpportunityKind),
        one_of("status", OpportunityStatus),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    source_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("sources.id", ondelete="SET NULL"), index=True)
    kind: Mapped[str] = mapped_column(String(16))
    title: Mapped[str] = mapped_column(String(500))
    url: Mapped[str | None] = mapped_column(Text)
    audience_track: Mapped[str | None] = mapped_column(String(16))
    grade_min: Mapped[int | None] = mapped_column(SmallInteger)
    grade_max: Mapped[int | None] = mapped_column(SmallInteger)
    format: Mapped[str | None] = mapped_column(String(16))
    price: Mapped[int | None]  # roubles
    hours_total: Mapped[int | None]
    hours_per_week: Mapped[int | None]
    starts_on: Mapped[date | None]
    deadline_on: Mapped[date | None] = mapped_column(index=True)
    ends_on: Mapped[date | None]
    status: Mapped[str] = mapped_column(
        String(16), default=OpportunityStatus.PENDING, server_default=OpportunityStatus.PENDING, index=True
    )
    is_stale: Mapped[bool] = mapped_column(default=False, server_default=false())
    verified_at: Mapped[datetime | None]
    current_version: Mapped[int] = mapped_column(default=0, server_default=text("0"))


class OpportunityRequirementModel(Base):
    """What an opportunity requires, in the unified format."""

    __tablename__ = "opportunity_requirements"
    __table_args__ = (one_of("type", RequirementType),)

    opportunity_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("opportunities.id", ondelete="CASCADE"), index=True)
    type: Mapped[str] = mapped_column(String(16))
    skill_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("skills.id", ondelete="RESTRICT"))
    min_level: Mapped[int | None] = mapped_column(SmallInteger)
    value: Mapped[dict[str, Any] | None]


class OpportunityOutcomeModel(Base):
    """What an opportunity gives, in the unified format."""

    __tablename__ = "opportunity_outcomes"
    __table_args__ = (
        one_of("type", OutcomeType),
        one_of("condition", OutcomeCondition),
    )

    opportunity_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("opportunities.id", ondelete="CASCADE"), index=True)
    type: Mapped[str] = mapped_column(String(32))
    condition: Mapped[str | None] = mapped_column(String(16))
    # The benefit applies only with an EGE score in ``subject`` not lower than this.
    confirm_min_score: Mapped[int | None] = mapped_column(SmallInteger)
    skill_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("skills.id", ondelete="RESTRICT"))
    level: Mapped[int | None] = mapped_column(SmallInteger)
    program_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("programs.id", ondelete="CASCADE"), index=True)
    subject: Mapped[str | None] = mapped_column(String(64))
    points: Mapped[int | None]
    next_opportunity_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("opportunities.id", ondelete="SET NULL"))


class OpportunityVersionModel(Base):
    """Extraction history and the outcome of the four automatic checks."""

    __tablename__ = "opportunity_versions"
    __table_args__ = (
        UniqueConstraint("opportunity_id", "version"),
        one_of("status", VersionStatus),
    )

    opportunity_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("opportunities.id", ondelete="CASCADE"))
    version: Mapped[int]
    snapshot: Mapped[dict[str, Any]]
    diff: Mapped[dict[str, Any] | None]
    source_excerpt: Mapped[str | None] = mapped_column(Text)
    checks: Mapped[dict[str, Any]]
    status: Mapped[str] = mapped_column(String(16), index=True)
