"""Public interface of the catalog module.

Other modules import only from this file. Every function takes the caller's
``AsyncSession`` and takes part in the caller's transaction.
"""

import uuid
from collections.abc import Iterable, Sequence
from datetime import date

from sqlalchemy.ext.asyncio import AsyncSession

from tnavigator.modules.catalog.domain.entities import (
    AdmissionStat,
    ExamRequirement,
    Opportunity,
    OpportunityFilter,
    Organization,
    Outcome,
    Program,
    Requirement,
)
from tnavigator.modules.catalog.domain.values import (
    SKILL_VOCABULARY,
    AudienceTrack,
    ExamKind,
    Funding,
    OpportunityFormat,
    OpportunityKind,
    OpportunityStatus,
    OrganizationKind,
    OutcomeCondition,
    OutcomeType,
    ProgramLevel,
    RequirementType,
    Subject,
)

__all__ = [
    "SKILL_VOCABULARY",
    "AdmissionStat",
    "AudienceTrack",
    "ExamKind",
    "ExamRequirement",
    "Funding",
    "Opportunity",
    "OpportunityFilter",
    "OpportunityFormat",
    "OpportunityKind",
    "OpportunityStatus",
    "Organization",
    "OrganizationKind",
    "Outcome",
    "OutcomeCondition",
    "OutcomeType",
    "Program",
    "ProgramLevel",
    "Requirement",
    "RequirementType",
    "Subject",
    "find_organizations",
    "get_admission_stats",
    "get_exam_requirements",
    "get_feed",
    "get_opportunities",
    "get_programs",
    "load_fixture_catalog",
    "search_opportunities",
    "search_programs",
]


async def get_opportunities(session: AsyncSession, ids: Sequence[uuid.UUID]) -> list[Opportunity]:
    """Opportunities with their requirements and outcomes, in the order of ``ids``. Unknown ids are skipped."""
    from tnavigator.modules.catalog.application import reading  # noqa: PLC0415 - keeps the interface light

    return await reading.get_opportunities(session, ids)


async def search_opportunities(
    session: AsyncSession, filter_: OpportunityFilter, *, limit: int = 50
) -> list[Opportunity]:
    """Nearest deadline first, records without a deadline last."""
    from tnavigator.modules.catalog.application import reading  # noqa: PLC0415

    return await reading.search_opportunities(session, filter_, limit=limit)


async def get_feed(
    session: AsyncSession,
    *,
    track: str | None = None,
    grade: int | None = None,
    free_only: bool = False,
    format: str | None = None,  # noqa: A002 - mirrors the column name
    exclude_ids: Iterable[uuid.UUID] = (),
    today: date | None = None,
    limit: int = 20,
    region: str | None = None,
) -> list[Opportunity]:
    """The feed for a person without a goal: published opportunities that fit the profile and are still open.

    Pass the answers of onboarding (``Profile.track``, ``grade``, ``not paid_prep``, ``format``, ``region``) and the
    opportunities the person has already reacted to. Kinds are mixed so that reactions tell directions apart.
    """
    from datetime import UTC, datetime  # noqa: PLC0415

    from tnavigator.modules.catalog.application import reading  # noqa: PLC0415

    return await reading.get_feed(
        session,
        track=track,
        grade=grade,
        free_only=free_only,
        format=format,
        exclude_ids=exclude_ids,
        today=today or datetime.now(UTC).date(),
        limit=limit,
        region=region,
    )


async def get_programs(session: AsyncSession, ids: Sequence[uuid.UUID]) -> list[Program]:
    """Unknown ids are skipped."""
    from tnavigator.modules.catalog.infrastructure import repository  # noqa: PLC0415

    return await repository.programs_by_ids(session, ids)


async def search_programs(
    session: AsyncSession, *, text: str | None = None, organization_id: uuid.UUID | None = None, limit: int = 50
) -> list[Program]:
    """Active programs. ``text`` matches the program name, its code and the university name."""
    from tnavigator.modules.catalog.infrastructure import repository  # noqa: PLC0415

    return await repository.search_programs(session, text=text, organization_id=organization_id, limit=limit)


async def get_admission_stats(session: AsyncSession, program_id: uuid.UUID) -> list[AdmissionStat]:
    """Passing scores of previous years, newest first, for budget and paid places separately.

    ``passing_score`` is empty when the university published none (for example, every budget place
    went to applicants admitted without exams).
    """
    from tnavigator.modules.catalog.infrastructure import repository  # noqa: PLC0415

    return await repository.admission_stats(session, program_id)


async def get_exam_requirements(session: AsyncSession, program_id: uuid.UUID) -> list[ExamRequirement]:
    """Newest year first. ``subject`` is a ``Subject`` code for EGE exams."""
    from tnavigator.modules.catalog.infrastructure import repository  # noqa: PLC0415

    return await repository.exam_requirements(session, program_id)


async def find_organizations(session: AsyncSession, name: str) -> list[Organization]:
    """Matches the official name and the colloquial aliases. Several results mean the caller should ask."""
    from tnavigator.modules.catalog.application import reading  # noqa: PLC0415

    return await reading.find_organizations(session, name)


async def load_fixture_catalog(session: AsyncSession) -> None:
    """Fills the catalog with the sources list and the small hand-verified data set.

    Real data without a language model key: for local runs and for other modules' tests.
    Safe to repeat. The same thing as ``make seed``.
    """
    from tnavigator.modules.catalog.application import seed  # noqa: PLC0415

    await seed.seed_catalog(session)
