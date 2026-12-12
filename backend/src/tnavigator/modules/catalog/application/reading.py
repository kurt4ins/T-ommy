"""Reading the catalog: what other modules and the API ask for."""

import uuid
from collections.abc import Iterable, Sequence
from datetime import date

from sqlalchemy.ext.asyncio import AsyncSession

from tnavigator.modules.catalog.application.skills import skill_codes
from tnavigator.modules.catalog.domain.entities import Opportunity, OpportunityFilter, Organization
from tnavigator.modules.catalog.domain.extraction import title_key
from tnavigator.modules.catalog.domain.feed import arrange_feed, in_region
from tnavigator.modules.catalog.domain.values import OpportunityKind, OpportunityStatus
from tnavigator.modules.catalog.infrastructure import repository

FEED_KINDS = (OpportunityKind.OLYMPIAD, OpportunityKind.COURSE, OpportunityKind.INTERNSHIP, OpportunityKind.EVENT)
FEED_POOL_SIZE = 200


async def get_opportunities(session: AsyncSession, ids: Sequence[uuid.UUID]) -> list[Opportunity]:
    rows = await repository.opportunity_rows(session, ids)
    found = [row.id for row, _ in rows]
    requirements = await repository.requirement_rows(session, found) if found else []
    outcomes = await repository.outcome_rows(session, found) if found else []
    uses_skills = any(r.skill_id for r in requirements) or any(o.skill_id for o in outcomes)
    codes = await skill_codes(session) if uses_skills else {}
    return [
        repository.to_opportunity(
            row,
            organization_name,
            [r for r in requirements if r.opportunity_id == row.id],
            [o for o in outcomes if o.opportunity_id == row.id],
            codes,
        )
        for row, organization_name in rows
    ]


async def search_opportunities(
    session: AsyncSession, filter_: OpportunityFilter, *, limit: int, exclude_ids: Iterable[uuid.UUID] = ()
) -> list[Opportunity]:
    ids = await repository.search_opportunity_ids(session, filter_, limit=limit, exclude_ids=exclude_ids)
    return await get_opportunities(session, ids)


async def get_feed(
    session: AsyncSession,
    *,
    track: str | None,
    grade: int | None,
    free_only: bool,
    format: str | None,  # noqa: A002 - mirrors the column name
    exclude_ids: Iterable[uuid.UUID],
    today: date,
    limit: int,
    region: str | None = None,
) -> list[Opportunity]:
    """Published opportunities a person can still act on, mixed by kind. Offers tied to other regions are left out."""
    filter_ = OpportunityFilter(
        kinds=FEED_KINDS,
        track=track,
        grade=grade,
        max_price=0 if free_only else None,
        format=format,
        deadline_from=today,
        statuses=(OpportunityStatus.PUBLISHED,),
    )
    pool = await search_opportunities(session, filter_, limit=FEED_POOL_SIZE, exclude_ids=exclude_ids)
    still_open = [o for o in pool if (o.ends_on is None or o.ends_on >= today) and in_region(o, region)]
    return arrange_feed(still_open, limit=limit)


async def find_organizations(session: AsyncSession, name: str) -> list[Organization]:
    """Exact matches of the name or an alias win; otherwise organizations whose name or alias contains the text."""
    wanted = title_key(name)
    if not wanted:
        return []
    rows = await repository.all_organizations(session)
    exact = [r for r in rows if wanted in {title_key(r.name), *(title_key(a) for a in r.aliases)}]
    partial = [r for r in rows if any(wanted in title_key(n) for n in (r.name, *r.aliases))]
    return [repository.to_organization(r) for r in (exact or partial)]
