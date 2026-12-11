"""The synthetic demo set: invented programs, olympiads, courses and internships for showing the product.

Nothing here was checked against a source. Its records carry no verification date and no source link,
and their versions are marked ``synthetic`` in ``checks``, so they never pass for verified data. The set
is loaded and taken away as a whole; taking it away archives its records instead of deleting them,
because plans may still refer to them.
"""

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from tnavigator.modules.catalog.application.seed import SYNTHETIC, load_seed_file, seed_fixtures
from tnavigator.modules.catalog.domain.extraction import title_key
from tnavigator.modules.catalog.domain.values import OpportunityStatus
from tnavigator.modules.catalog.infrastructure import repository
from tnavigator.modules.catalog.infrastructure.models import OpportunityModel, OrganizationModel, ProgramModel

DEMO_FILE = "demo.json"


async def load_demo(session: AsyncSession, data: dict[str, Any] | None = None) -> dict[str, int]:
    """Adds the demo set, or brings back a demo set taken away earlier. Safe to repeat."""
    data = data if data is not None else load_seed_file(DEMO_FILE)
    added = {"organizations": 0, "restored": 0}
    for entry in data["organizations"]:
        if await repository.get_organization_by_name(session, entry["name"]) is None:
            session.add(OrganizationModel(name=entry["name"], kind=entry["kind"], site_url=None, aliases=[]))
            added["organizations"] += 1
    await session.flush()
    for program in await _demo_programs(session, data):
        if not program.is_active:
            program.is_active = True
            added["restored"] += 1
    for opportunity in await _demo_opportunities(session, data):
        if opportunity.status == OpportunityStatus.ARCHIVED:
            opportunity.status = OpportunityStatus.PUBLISHED
            added["restored"] += 1
    await session.flush()
    added.update(await seed_fixtures(session, data, synthetic=True))
    return added


async def remove_demo(session: AsyncSession, data: dict[str, Any] | None = None) -> dict[str, int]:
    """Hides every record of the demo set from search, the feed and new plans. Real records are not touched."""
    data = data if data is not None else load_seed_file(DEMO_FILE)
    removed = {"programs": 0, "opportunities": 0}
    for program in await _demo_programs(session, data):
        if program.is_active:
            program.is_active = False
            removed["programs"] += 1
    for opportunity in await _demo_opportunities(session, data):
        if opportunity.status != OpportunityStatus.ARCHIVED:
            opportunity.status = OpportunityStatus.ARCHIVED
            removed["opportunities"] += 1
    await session.flush()
    return removed


async def _demo_programs(session: AsyncSession, data: dict[str, Any]) -> list[ProgramModel]:
    """Programs named in the demo set. The verified set shares none of them: a test keeps it so."""
    found = []
    for entry in data["programs"]:
        organization = await repository.get_organization_by_name(session, entry["organization"])
        if organization is None:
            continue
        program = await repository.find_program(session, organization.id, entry["name"])
        if program is not None:
            found.append(program)
    return found


async def _demo_opportunities(session: AsyncSession, data: dict[str, Any]) -> list[OpportunityModel]:
    """Opportunities of the demo set: same organization and title, and first written from the demo set."""
    found = []
    for entry in data["opportunities"]:
        organization = await repository.get_organization_by_name(session, entry["organization"])
        if organization is None:
            continue
        for opportunity in await repository.opportunities_of_organization(session, organization.id):
            if title_key(opportunity.title) != title_key(entry["title"]):
                continue
            first = await repository.version(session, opportunity.id, 1)
            if first is not None and SYNTHETIC in (first.checks or {}):
                found.append(opportunity)
    return found
