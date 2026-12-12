"""Filling of the catalog: the list of sources and the small hand-verified data set.

Everything here is safe to repeat. A record that came from this data set follows it: when the
set changes, the record gets a new version by the usual rules of the catalog. A record the
crawler or a person has changed since is left as it is, and so are programs that already exist.
"""

import json
from datetime import UTC, datetime
from importlib import resources
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from tnavigator.modules.accompaniment import interface as accompaniment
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
    """Sources first, then the hand-verified records. Returns how many rows of each kind were added or updated."""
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


MANUAL = "manual"
"""Mark in ``opportunity_versions.checks`` of a version written from the hand-verified data set."""
SYNTHETIC = "synthetic"
"""Mark in ``opportunity_versions.checks`` of a version written from the synthetic demo set."""


async def seed_fixtures(session: AsyncSession, data: dict[str, Any], *, synthetic: bool = False) -> dict[str, int]:
    """Programs and opportunities of a data set. A synthetic set gets no verification date and says so in ``checks``."""
    mark = SYNTHETIC if synthetic else MANUAL
    added = {"programs": 0, "opportunities": 0, "updated": 0}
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

    for entry in _next_stages_first(data["opportunities"]):
        organization = await _organization(session, entry["organization"])
        siblings = await repository.opportunities_of_organization(session, organization.id)
        if synthetic:
            verified_at = None
            checks: dict[str, Any] = {"passed": True, SYNTHETIC: {"note": entry["note"]}}
        else:
            verified_on = entry.get("verified_on") or data["verified_on"]  # a record checked later says so itself
            verified_at = datetime.fromisoformat(verified_on).replace(hour=12, tzinfo=UTC)
            checks = {"passed": True, MANUAL: {"verified_on": verified_on, "note": entry["note"]}}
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
        excerpt = "\n".join(entry["excerpt"])
        existing = next((o for o in siblings if title_key(o.title) == title_key(entry["title"])), None)
        if existing is not None:
            added["updated"] += await _follow_the_set(
                session, existing, snapshot=snapshot, excerpt=excerpt, checks=checks, verified_at=verified_at, mark=mark
            )
            continue
        source_id = await session.scalar(select(SourceModel.id).where(SourceModel.url == entry["source_url"]))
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
        version = OpportunityVersionModel(
            opportunity_id=opportunity.id,
            version=1,
            snapshot=snapshot,
            diff=None,
            source_excerpt=excerpt,
            checks=checks,
            status=VersionStatus.AUTO_PUBLISHED,
        )
        session.add(version)
        await session.flush()
        await publishing.apply_snapshot(session, opportunity, snapshot)
        opportunity.status = OpportunityStatus.PUBLISHED
        opportunity.verified_at = verified_at
        opportunity.current_version = 1
        added["opportunities"] += 1
    await session.flush()
    return added


async def _follow_the_set(
    session: AsyncSession,
    opportunity: OpportunityModel,
    *,
    snapshot: snapshots.Snapshot,
    excerpt: str,
    checks: dict[str, Any],
    verified_at: datetime | None,
    mark: str,
) -> int:
    """Brings a record that came from the data set up to the set. Returns 1 when a new version was published.

    The record is ours to update only while its latest version is the published one and was written
    from this kind of data set: anything the crawler or a person did after that wins over the set.
    """
    latest = await repository.latest_version(session, opportunity.id)
    from_the_set = (
        latest is not None
        and latest.version == opportunity.current_version
        and latest.status == VersionStatus.AUTO_PUBLISHED
        and mark in (latest.checks or {})
    )
    if not from_the_set or opportunity.status != OpportunityStatus.PUBLISHED:
        return 0
    previous = await publishing.current_snapshot(session, opportunity)
    changes = snapshots.diff(previous, snapshot)
    if not changes:
        return 0
    version = OpportunityVersionModel(
        opportunity_id=opportunity.id,
        version=await publishing.next_version_number(session, opportunity),
        snapshot=snapshot,
        diff=changes,
        source_excerpt=excerpt,
        checks=checks,
        status=VersionStatus.AUTO_PUBLISHED,
    )
    session.add(version)
    await session.flush()
    await publishing.publish(
        session,
        opportunity,
        version,
        previous=previous,
        now=verified_at or datetime.now(UTC),
        origin=accompaniment.EventOrigin.STAFF,
    )
    opportunity.verified_at = verified_at  # a synthetic record is never shown as verified
    return 1


def _next_stages_first(entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """A record another one leads to is written first, so that the link to it is found on the first run."""
    targets = {title_key(o["next_title"]) for e in entries for o in e["outcomes"] if o.get("next_title")}
    return sorted(entries, key=lambda e: title_key(e["title"]) not in targets)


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
