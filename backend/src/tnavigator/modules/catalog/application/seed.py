"""First filling of the catalog: the list of sources and the small hand-verified data set.

Everything here is safe to repeat: what already exists is left as it is, so a later run
never overwrites what the crawler or a person has changed since.
"""

import json
from datetime import UTC, datetime
from importlib import resources
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from tnavigator.modules.catalog.application import publishing
from tnavigator.modules.catalog.domain import snapshot as snapshots
from tnavigator.modules.catalog.domain.extraction import title_key
from tnavigator.modules.catalog.domain.values import OpportunityStatus, VersionStatus
from tnavigator.modules.catalog.infrastructure import repository
from tnavigator.modules.catalog.infrastructure.models import (
    OpportunityModel,
    OpportunityVersionModel,
    OrganizationModel,
    ProgramAdmissionStatModel,
    ProgramExamRequirementModel,
    ProgramModel,
    SourceModel,
)

SEED_PACKAGE = "tnavigator.modules.catalog.seed_data"


def load_seed_file(name: str) -> dict[str, Any]:
    data: dict[str, Any] = json.loads(resources.files(SEED_PACKAGE).joinpath(name).read_text(encoding="utf-8"))
    return data


async def seed_catalog(session: AsyncSession) -> dict[str, int]:
    """Sources first, then the hand-verified records. Returns how many rows of each kind were added."""
    added = await seed_sources(session, load_seed_file("sources.json"))
    added.update(await seed_fixtures(session, load_seed_file("fixtures.json")))
    return added


async def seed_sources(session: AsyncSession, data: dict[str, Any]) -> dict[str, int]:
    added = {"organizations": 0, "sources": 0}
    for entry in data["organizations"]:
        organization = await repository.get_organization_by_name(session, entry["name"])
        if organization is None:
            session.add(
                OrganizationModel(
                    name=entry["name"], kind=entry["kind"], site_url=entry["site_url"], aliases=entry["aliases"]
                )
            )
            added["organizations"] += 1
    await session.flush()
    for entry in data["sources"]:
        if await session.scalar(select(SourceModel.id).where(SourceModel.url == entry["url"])) is not None:
            continue
        organization = await _organization(session, entry["organization"])
        session.add(
            SourceModel(
                organization_id=organization.id,
                url=entry["url"],
                kind=entry["kind"],
                crawl_interval_hours=entry["crawl_interval_hours"],
            )
        )
        added["sources"] += 1
    await session.flush()
    return added


async def seed_fixtures(session: AsyncSession, data: dict[str, Any]) -> dict[str, int]:
    added = {"programs": 0, "opportunities": 0}
    for entry in data["programs"]:
        organization = await _organization(session, entry["organization"])
        if await repository.find_program(session, organization.id, entry["name"]) is not None:
            continue
        program = ProgramModel(
            organization_id=organization.id,
            name=entry["name"],
            code=entry["code"],
            level=entry["level"],
            tuition_price=entry["tuition_price"],
            max_total_score=entry["max_total_score"],
        )
        session.add(program)
        await session.flush()
        session.add_all(ProgramAdmissionStatModel(program_id=program.id, **row) for row in entry["admission_stats"])
        session.add_all(ProgramExamRequirementModel(program_id=program.id, **row) for row in entry["exam_requirements"])
        added["programs"] += 1
    await session.flush()

    for entry in data["opportunities"]:
        organization = await _organization(session, entry["organization"])
        siblings = await repository.opportunities_of_organization(session, organization.id)
        if any(title_key(o.title) == title_key(entry["title"]) for o in siblings):
            continue
        source_id = await session.scalar(select(SourceModel.id).where(SourceModel.url == entry["source_url"]))
        verified_on = entry.get("verified_on") or data["verified_on"]  # a record checked later says so itself
        opportunity = OpportunityModel(
            organization_id=organization.id,
            source_id=source_id,
            kind=entry["kind"],
            title=entry["title"],
            url=entry["url"],
            status=OpportunityStatus.PENDING,
        )
        session.add(opportunity)
        await session.flush()
        snapshot = snapshots.canonical(
            {
                **entry,
                "outcomes": [
                    {
                        **outcome,
                        "program_id": await _program_id(session, outcome["program"]),
                        "next_opportunity_id": next(
                            (
                                str(o.id)
                                for o in siblings
                                if title_key(o.title) == title_key(outcome["next_title"] or "")
                            ),
                            None,
                        ),
                    }
                    for outcome in entry["outcomes"]
                ],
            }
        )
        version = OpportunityVersionModel(
            opportunity_id=opportunity.id,
            version=1,
            snapshot=snapshot,
            diff=None,
            source_excerpt="\n".join(entry["excerpt"]),
            checks={"passed": True, "manual": {"verified_on": verified_on, "note": entry["note"]}},
            status=VersionStatus.AUTO_PUBLISHED,
        )
        session.add(version)
        await session.flush()
        await publishing.apply_snapshot(session, opportunity, snapshot)
        opportunity.status = OpportunityStatus.PUBLISHED
        opportunity.verified_at = datetime.fromisoformat(verified_on).replace(hour=12, tzinfo=UTC)
        opportunity.current_version = 1
        added["opportunities"] += 1
    await session.flush()
    return added


async def _organization(session: AsyncSession, name: str) -> OrganizationModel:
    organization = await repository.get_organization_by_name(session, name)
    if organization is None:
        raise LookupError(f"Seed data refers to an unknown organization: {name}")
    return organization


async def _program_id(session: AsyncSession, ref: dict[str, str] | None) -> str | None:
    if ref is None:
        return None
    organization = await _organization(session, ref["organization"])
    program = await repository.find_program(session, organization.id, ref["name"])
    if program is None:
        raise LookupError(f"Seed data refers to an unknown program: {ref}")
    return str(program.id)
