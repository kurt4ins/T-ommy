"""Public interface of the catalog module.

Other modules import only from this file. Every function takes the caller's
``AsyncSession`` and takes part in the caller's transaction.

Stub: the signatures are the agreed contract, the bodies arrive with the
"catalog" work. Change a signature only together with its callers.
"""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from tnavigator.modules.catalog.domain.values import (
    ExamKind,
    Funding,
    OpportunityKind,
    OpportunityStatus,
    OrganizationKind,
    OutcomeCondition,
    OutcomeType,
    RequirementType,
)

__all__ = [
    "AdmissionStat",
    "ExamKind",
    "ExamRequirement",
    "Funding",
    "Opportunity",
    "OpportunityFilter",
    "OpportunityKind",
    "OpportunityStatus",
    "Organization",
    "OrganizationKind",
    "Outcome",
    "OutcomeCondition",
    "OutcomeType",
    "Program",
    "Requirement",
    "RequirementType",
    "find_organizations",
    "get_admission_stats",
    "get_exam_requirements",
    "get_opportunities",
    "get_programs",
    "search_opportunities",
    "search_programs",
]


@dataclass(frozen=True, slots=True)
class Organization:
    id: uuid.UUID
    name: str
    kind: OrganizationKind
    site_url: str | None
    aliases: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Requirement:
    """What an opportunity requires. ``value`` holds the type-specific part."""

    type: RequirementType
    skill_code: str | None
    min_level: int | None
    value: dict[str, Any] | None


@dataclass(frozen=True, slots=True)
class Outcome:
    """What an opportunity gives, and under which condition."""

    id: uuid.UUID
    type: OutcomeType
    condition: OutcomeCondition | None
    confirm_min_score: int | None
    skill_code: str | None
    level: int | None
    program_id: uuid.UUID | None
    subject: str | None
    points: int | None
    next_opportunity_id: uuid.UUID | None


@dataclass(frozen=True, slots=True)
class Opportunity:
    id: uuid.UUID
    organization_id: uuid.UUID
    organization_name: str
    kind: OpportunityKind
    title: str
    url: str | None
    audience_track: str | None
    grade_min: int | None
    grade_max: int | None
    format: str | None
    price: int | None
    hours_total: int | None
    hours_per_week: int | None
    starts_on: date | None
    deadline_on: date | None
    ends_on: date | None
    status: OpportunityStatus
    is_stale: bool
    """The last crawl failed its checks: the data is the last published one, "being clarified"."""
    verified_at: datetime | None
    requirements: tuple[Requirement, ...]
    outcomes: tuple[Outcome, ...]


@dataclass(frozen=True, slots=True)
class Program:
    id: uuid.UUID
    organization_id: uuid.UUID
    organization_name: str
    name: str
    code: str | None
    level: str
    tuition_price: int | None
    max_total_score: int | None
    """Scale of the program (300, 400 or 500). Totals of different scales are not comparable."""
    is_active: bool


@dataclass(frozen=True, slots=True)
class AdmissionStat:
    year: int
    funding: Funding
    passing_score: int | None
    places: int | None


@dataclass(frozen=True, slots=True)
class ExamRequirement:
    year: int
    subject: str
    exam_kind: ExamKind
    min_score: int | None
    choice_group: int | None
    """Rows sharing a number are alternatives: one subject of the group is taken."""


@dataclass(frozen=True, slots=True)
class OpportunityFilter:
    """All conditions are optional and combined with AND."""

    kinds: Sequence[OpportunityKind] = ()
    track: str | None = None
    grade: int | None = None
    max_price: int | None = None
    format: str | None = None
    deadline_from: date | None = None
    text: str | None = None
    statuses: Sequence[OpportunityStatus] = field(default=(OpportunityStatus.PUBLISHED,))


async def get_opportunities(session: AsyncSession, ids: Sequence[uuid.UUID]) -> list[Opportunity]:
    """Opportunities with their requirements and outcomes. Unknown ids are skipped."""
    raise NotImplementedError


async def search_opportunities(
    session: AsyncSession, filter_: OpportunityFilter, *, limit: int = 50
) -> list[Opportunity]:
    raise NotImplementedError


async def get_programs(session: AsyncSession, ids: Sequence[uuid.UUID]) -> list[Program]:
    """Unknown ids are skipped."""
    raise NotImplementedError


async def search_programs(
    session: AsyncSession, *, text: str | None = None, organization_id: uuid.UUID | None = None, limit: int = 50
) -> list[Program]:
    raise NotImplementedError


async def get_admission_stats(session: AsyncSession, program_id: uuid.UUID) -> list[AdmissionStat]:
    """Passing scores of previous years, for budget and paid places separately."""
    raise NotImplementedError


async def get_exam_requirements(session: AsyncSession, program_id: uuid.UUID) -> list[ExamRequirement]:
    raise NotImplementedError


async def find_organizations(session: AsyncSession, name: str) -> list[Organization]:
    """Matches the official name and the colloquial aliases. Several results mean the caller should ask."""
    raise NotImplementedError
