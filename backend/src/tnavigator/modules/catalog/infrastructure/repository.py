"""Queries to the catalog's own tables."""

import uuid
from collections.abc import Iterable, Sequence
from datetime import datetime, timedelta

from sqlalchemy import func, or_, select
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
    CRAWLED_SOURCE_KINDS,
    AudienceTrack,
    ExamKind,
    Funding,
    OpportunityFormat,
    OpportunityKind,
    OpportunityStatus,
    OrganizationKind,
    OutcomeCondition,
    OutcomeType,
    RequirementType,
    VersionStatus,
)
from tnavigator.modules.catalog.infrastructure.models import (
    OpportunityModel,
    OpportunityOutcomeModel,
    OpportunityRequirementModel,
    OpportunityVersionModel,
    OrganizationModel,
    ProgramAdmissionStatModel,
    ProgramExamRequirementModel,
    ProgramModel,
    SourceModel,
)

# Organizations -------------------------------------------------------------------------------


def to_organization(row: OrganizationModel) -> Organization:
    return Organization(
        id=row.id, name=row.name, kind=OrganizationKind(row.kind), site_url=row.site_url, aliases=tuple(row.aliases)
    )


async def all_organizations(session: AsyncSession) -> list[OrganizationModel]:
    return list(await session.scalars(select(OrganizationModel).order_by(OrganizationModel.name)))


async def get_organization_by_name(session: AsyncSession, name: str) -> OrganizationModel | None:
    return await session.scalar(select(OrganizationModel).where(OrganizationModel.name == name))


# Programs ------------------------------------------------------------------------------------


def to_program(row: ProgramModel, organization_name: str) -> Program:
    return Program(
        id=row.id,
        organization_id=row.organization_id,
        organization_name=organization_name,
        name=row.name,
        code=row.code,
        level=row.level,
        tuition_price=row.tuition_price,
        max_total_score=row.max_total_score,
        is_active=row.is_active,
    )


async def programs_by_ids(session: AsyncSession, ids: Sequence[uuid.UUID]) -> list[Program]:
    if not ids:
        return []
    rows = await session.execute(
        select(ProgramModel, OrganizationModel.name)
        .join(OrganizationModel, OrganizationModel.id == ProgramModel.organization_id)
        .where(ProgramModel.id.in_(ids))
        .order_by(OrganizationModel.name, ProgramModel.name)
    )
    return [to_program(program, organization_name) for program, organization_name in rows]


async def search_programs(
    session: AsyncSession, *, text: str | None, organization_id: uuid.UUID | None, limit: int
) -> list[Program]:
    query = (
        select(ProgramModel, OrganizationModel.name)
        .join(OrganizationModel, OrganizationModel.id == ProgramModel.organization_id)
        .where(ProgramModel.is_active)
        .order_by(OrganizationModel.name, ProgramModel.name)
        .limit(limit)
    )
    if organization_id is not None:
        query = query.where(ProgramModel.organization_id == organization_id)
    if text and text.strip():
        pattern = f"%{_escape_like(text.strip())}%"
        query = query.where(
            or_(
                ProgramModel.name.ilike(pattern),
                ProgramModel.code.ilike(pattern),
                OrganizationModel.name.ilike(pattern),
            )
        )
    rows = await session.execute(query)
    return [to_program(program, organization_name) for program, organization_name in rows]


async def find_program(session: AsyncSession, organization_id: uuid.UUID, name: str) -> ProgramModel | None:
    return await session.scalar(
        select(ProgramModel).where(
            ProgramModel.organization_id == organization_id, func.lower(ProgramModel.name) == name.lower()
        )
    )


async def admission_stats(session: AsyncSession, program_id: uuid.UUID) -> list[AdmissionStat]:
    rows = await session.scalars(
        select(ProgramAdmissionStatModel)
        .where(ProgramAdmissionStatModel.program_id == program_id)
        .order_by(ProgramAdmissionStatModel.year.desc(), ProgramAdmissionStatModel.funding)
    )
    return [
        AdmissionStat(year=r.year, funding=Funding(r.funding), passing_score=r.passing_score, places=r.places)
        for r in rows
    ]


async def exam_requirements(session: AsyncSession, program_id: uuid.UUID) -> list[ExamRequirement]:
    rows = await session.scalars(
        select(ProgramExamRequirementModel)
        .where(ProgramExamRequirementModel.program_id == program_id)
        .order_by(
            ProgramExamRequirementModel.year.desc(),
            ProgramExamRequirementModel.choice_group.nulls_first(),
            ProgramExamRequirementModel.subject,
        )
    )
    return [
        ExamRequirement(
            year=r.year,
            subject=r.subject,
            exam_kind=ExamKind(r.exam_kind),
            min_score=r.min_score,
            choice_group=r.choice_group,
        )
        for r in rows
    ]


# Opportunities -------------------------------------------------------------------------------


def _escape_like(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


async def search_opportunity_ids(
    session: AsyncSession,
    filter_: OpportunityFilter,
    *,
    limit: int,
    exclude_ids: Iterable[uuid.UUID] = (),
) -> list[uuid.UUID]:
    m = OpportunityModel
    query = select(m.id).order_by(m.deadline_on.nulls_last(), m.title, m.id).limit(limit)
    if filter_.statuses:
        query = query.where(m.status.in_([str(s) for s in filter_.statuses]))
    if filter_.kinds:
        query = query.where(m.kind.in_([str(k) for k in filter_.kinds]))
    if filter_.track is not None:
        query = query.where(or_(m.audience_track.is_(None), m.audience_track.in_([filter_.track, AudienceTrack.ANY])))
    if filter_.grade is not None:
        query = query.where(
            or_(m.grade_min.is_(None), m.grade_min <= filter_.grade),
            or_(m.grade_max.is_(None), m.grade_max >= filter_.grade),
        )
    if filter_.max_price is not None:
        query = query.where(or_(m.price.is_(None), m.price <= filter_.max_price))
    if filter_.format is not None and filter_.format != OpportunityFormat.ANY:
        query = query.where(or_(m.format.is_(None), m.format.in_([filter_.format, OpportunityFormat.ANY])))
    if filter_.deadline_from is not None:
        query = query.where(or_(m.deadline_on.is_(None), m.deadline_on >= filter_.deadline_from))
    if filter_.text and filter_.text.strip():
        pattern = f"%{_escape_like(filter_.text.strip())}%"
        query = query.join(OrganizationModel, OrganizationModel.id == m.organization_id).where(
            or_(m.title.ilike(pattern), OrganizationModel.name.ilike(pattern))
        )
    excluded = list(exclude_ids)
    if excluded:
        query = query.where(m.id.not_in(excluded))
    return list(await session.scalars(query))


async def opportunity_rows(session: AsyncSession, ids: Sequence[uuid.UUID]) -> list[tuple[OpportunityModel, str]]:
    """Rows in the order of ``ids``, each with its organization's name."""
    if not ids:
        return []
    rows = await session.execute(
        select(OpportunityModel, OrganizationModel.name)
        .join(OrganizationModel, OrganizationModel.id == OpportunityModel.organization_id)
        .where(OpportunityModel.id.in_(ids))
    )
    by_id = {row.id: (row, name) for row, name in rows}
    return [by_id[i] for i in dict.fromkeys(ids) if i in by_id]


async def requirement_rows(session: AsyncSession, ids: Sequence[uuid.UUID]) -> list[OpportunityRequirementModel]:
    m = OpportunityRequirementModel
    return list(await session.scalars(select(m).where(m.opportunity_id.in_(ids)).order_by(m.created_at, m.id)))


async def outcome_rows(session: AsyncSession, ids: Sequence[uuid.UUID]) -> list[OpportunityOutcomeModel]:
    m = OpportunityOutcomeModel
    return list(await session.scalars(select(m).where(m.opportunity_id.in_(ids)).order_by(m.created_at, m.id)))


def to_opportunity(
    row: OpportunityModel,
    organization_name: str,
    requirements: Iterable[OpportunityRequirementModel],
    outcomes: Iterable[OpportunityOutcomeModel],
    skill_codes: dict[uuid.UUID, str],
) -> Opportunity:
    return Opportunity(
        id=row.id,
        organization_id=row.organization_id,
        organization_name=organization_name,
        kind=OpportunityKind(row.kind),
        title=row.title,
        url=row.url,
        audience_track=row.audience_track,
        grade_min=row.grade_min,
        grade_max=row.grade_max,
        format=row.format,
        price=row.price,
        hours_total=row.hours_total,
        hours_per_week=row.hours_per_week,
        starts_on=row.starts_on,
        deadline_on=row.deadline_on,
        ends_on=row.ends_on,
        status=OpportunityStatus(row.status),
        is_stale=row.is_stale,
        verified_at=row.verified_at,
        requirements=tuple(
            Requirement(
                type=RequirementType(r.type),
                skill_code=skill_codes.get(r.skill_id) if r.skill_id else None,
                min_level=r.min_level,
                value=r.value,
            )
            for r in requirements
        ),
        outcomes=tuple(
            Outcome(
                id=o.id,
                type=OutcomeType(o.type),
                condition=OutcomeCondition(o.condition) if o.condition else None,
                confirm_min_score=o.confirm_min_score,
                skill_code=skill_codes.get(o.skill_id) if o.skill_id else None,
                level=o.level,
                program_id=o.program_id,
                subject=o.subject,
                points=o.points,
                next_opportunity_id=o.next_opportunity_id,
            )
            for o in outcomes
        ),
    )


async def opportunities_of_source(session: AsyncSession, source_id: uuid.UUID) -> list[OpportunityModel]:
    return list(await session.scalars(select(OpportunityModel).where(OpportunityModel.source_id == source_id)))


async def opportunities_of_organization(session: AsyncSession, organization_id: uuid.UUID) -> list[OpportunityModel]:
    return list(
        await session.scalars(select(OpportunityModel).where(OpportunityModel.organization_id == organization_id))
    )


# Versions ------------------------------------------------------------------------------------


async def latest_version(session: AsyncSession, opportunity_id: uuid.UUID) -> OpportunityVersionModel | None:
    m = OpportunityVersionModel
    return await session.scalar(select(m).where(m.opportunity_id == opportunity_id).order_by(m.version.desc()).limit(1))


async def version(session: AsyncSession, opportunity_id: uuid.UUID, number: int) -> OpportunityVersionModel | None:
    m = OpportunityVersionModel
    return await session.scalar(select(m).where(m.opportunity_id == opportunity_id, m.version == number))


async def opportunity_ids_awaiting_review(session: AsyncSession, ids: Sequence[uuid.UUID]) -> set[uuid.UUID]:
    """Opportunities with a quarantined extraction newer than what is published."""
    if not ids:
        return set()
    v = OpportunityVersionModel
    rows = await session.scalars(
        select(v.opportunity_id)
        .join(OpportunityModel, OpportunityModel.id == v.opportunity_id)
        .where(
            v.opportunity_id.in_(ids),
            v.status == VersionStatus.QUARANTINED,
            v.version > OpportunityModel.current_version,
        )
    )
    return set(rows)


async def quarantined_versions(
    session: AsyncSession, *, limit: int
) -> list[tuple[OpportunityVersionModel, OpportunityModel, str, str | None]]:
    v = OpportunityVersionModel
    rows = await session.execute(
        select(v, OpportunityModel, OrganizationModel.name, SourceModel.url)
        .join(OpportunityModel, OpportunityModel.id == v.opportunity_id)
        .join(OrganizationModel, OrganizationModel.id == OpportunityModel.organization_id)
        .outerjoin(SourceModel, SourceModel.id == OpportunityModel.source_id)
        .where(v.status == VersionStatus.QUARANTINED)
        .order_by(v.created_at.desc(), v.id)
        .limit(limit)
    )
    return [(version, opportunity, name, url) for version, opportunity, name, url in rows]


# Sources -------------------------------------------------------------------------------------


async def due_source_ids(session: AsyncSession, now: datetime) -> list[uuid.UUID]:
    """Crawled kinds of sources that were never visited or whose interval has passed."""
    m = SourceModel
    rows = await session.execute(
        select(m.id, m.last_crawled_at, m.crawl_interval_hours)
        .where(m.kind.in_([str(k) for k in CRAWLED_SOURCE_KINDS]))
        .order_by(m.last_crawled_at.nulls_first(), m.url)
    )
    return [
        source_id
        for source_id, crawled_at, interval in rows
        if crawled_at is None or crawled_at + timedelta(hours=interval) <= now
    ]


async def published_olympiads(session: AsyncSession) -> list[OpportunityModel]:
    m = OpportunityModel
    return list(
        await session.scalars(
            select(m)
            .where(m.kind == OpportunityKind.OLYMPIAD, m.status == OpportunityStatus.PUBLISHED)
            .order_by(m.title)
        )
    )


async def program_ids_of_organization(session: AsyncSession, organization_id: uuid.UUID) -> set[str]:
    rows = await session.scalars(select(ProgramModel.id).where(ProgramModel.organization_id == organization_id))
    return {str(program_id) for program_id in rows}
