"""What the catalog hands to other modules: plain immutable objects, never table rows."""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any

from tnavigator.errors import ConflictError, NotFoundError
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
    """All conditions are optional and combined with AND.

    A record whose field is unknown (empty) passes the condition on that field:
    an unknown price is not hidden by ``max_price``.
    """

    kinds: Sequence[OpportunityKind] = ()
    track: str | None = None
    grade: int | None = None
    max_price: int | None = None
    format: str | None = None
    deadline_from: date | None = None
    text: str | None = None
    statuses: Sequence[OpportunityStatus] = field(default=(OpportunityStatus.PUBLISHED,))


@dataclass(frozen=True, slots=True)
class QuarantinedVersion:
    """An extraction that failed the automatic checks and waits for a person's decision."""

    id: uuid.UUID
    opportunity_id: uuid.UUID
    organization_name: str
    title: str
    source_url: str | None
    version: int
    is_new_record: bool
    """True when nothing is published yet: accepting publishes the record for the first time."""
    snapshot: dict[str, Any]
    diff: dict[str, Any] | None
    checks: dict[str, Any]
    source_excerpt: str | None
    created_at: datetime


@dataclass(frozen=True, slots=True)
class CrawlReport:
    """What one visit of a source did."""

    status: str
    published: int = 0
    quarantined: int = 0
    unchanged: int = 0
    events: int = 0


class SourceNotFoundError(NotFoundError):
    code = "source_not_found"
    detail = "Такого источника нет"


class VersionNotFoundError(NotFoundError):
    code = "version_not_found"
    detail = "Такой записи на проверке нет"


class VersionNotQuarantinedError(ConflictError):
    code = "version_not_quarantined"
    detail = "Эту запись уже разобрали. Обнови список"


class VersionOutdatedError(ConflictError):
    code = "version_outdated"
    detail = "С тех пор опубликована более новая версия. Эту можно только отклонить"


class OpportunityNotFoundError(NotFoundError):
    code = "opportunity_not_found"
    detail = "Такой возможности нет в каталоге"


class ProgramNotFoundError(NotFoundError):
    code = "program_not_found"
    detail = "Такой программы нет в каталоге"
