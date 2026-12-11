"""Writing a checked record into the catalog tables and telling the rest of the system it changed."""

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from tnavigator.modules.accompaniment import interface as accompaniment
from tnavigator.modules.catalog.application.skills import skill_codes, skill_ids
from tnavigator.modules.catalog.domain import snapshot as snapshots
from tnavigator.modules.catalog.domain.extraction import DATE_FIELDS, INT_FIELDS
from tnavigator.modules.catalog.domain.snapshot import OUTCOME_IDENTITY, Snapshot
from tnavigator.modules.catalog.domain.values import OpportunityStatus, VersionStatus
from tnavigator.modules.catalog.infrastructure import repository
from tnavigator.modules.catalog.infrastructure.models import (
    OpportunityModel,
    OpportunityOutcomeModel,
    OpportunityRequirementModel,
    OpportunityVersionModel,
)


async def current_snapshot(session: AsyncSession, opportunity: OpportunityModel) -> Snapshot:
    """The record as it is in the tables now, in the form versions are compared in."""
    requirements = await repository.requirement_rows(session, [opportunity.id])
    outcomes = await repository.outcome_rows(session, [opportunity.id])
    uses_skills = any(r.skill_id for r in requirements) or any(o.skill_id for o in outcomes)
    codes = await skill_codes(session) if uses_skills else {}
    snapshot: Snapshot = {
        "title": opportunity.title,
        "kind": opportunity.kind,
        "url": opportunity.url,
        "audience_track": opportunity.audience_track,
        "format": opportunity.format,
        **{name: getattr(opportunity, name) for name in INT_FIELDS},
        **{name: _iso(getattr(opportunity, name)) for name in DATE_FIELDS},
        "requirements": [
            {
                "type": r.type,
                "skill_code": codes.get(r.skill_id) if r.skill_id else None,
                "min_level": r.min_level,
                "value": r.value,
            }
            for r in requirements
        ],
        "outcomes": [
            {
                "type": o.type,
                "condition": o.condition,
                "confirm_min_score": o.confirm_min_score,
                "skill_code": codes.get(o.skill_id) if o.skill_id else None,
                "level": o.level,
                "program_id": str(o.program_id) if o.program_id else None,
                "subject": o.subject,
                "points": o.points,
                "next_opportunity_id": str(o.next_opportunity_id) if o.next_opportunity_id else None,
            }
            for o in outcomes
        ],
    }
    return snapshots.canonical(snapshot)


def _iso(value: date | None) -> str | None:
    return value.isoformat() if value else None


def _uuid(value: str | None) -> uuid.UUID | None:
    return uuid.UUID(value) if value else None


async def apply_snapshot(session: AsyncSession, opportunity: OpportunityModel, snapshot: Snapshot) -> None:
    """Makes the tables say what the snapshot says.

    Outcomes that stay the same in essence keep their rows: plans refer to them by id.
    """
    opportunity.title = snapshot["title"]
    opportunity.kind = snapshot["kind"]
    opportunity.url = snapshot.get("url")
    opportunity.audience_track = snapshot.get("audience_track")
    opportunity.format = snapshot.get("format")
    for name in INT_FIELDS:
        setattr(opportunity, name, snapshot.get(name))
    for name in DATE_FIELDS:
        setattr(opportunity, name, date.fromisoformat(snapshot[name]) if snapshot.get(name) else None)

    requirements = snapshot.get("requirements", [])
    outcomes = snapshot.get("outcomes", [])
    outcome_rows = await repository.outcome_rows(session, [opportunity.id])
    needs_skills = (
        any(r.get("skill_code") for r in requirements)
        or any(o.get("skill_code") for o in outcomes)
        or any(row.skill_id for row in outcome_rows)
    )
    ids = await skill_ids(session) if needs_skills else {}

    for stale in await repository.requirement_rows(session, [opportunity.id]):
        await session.delete(stale)
    for requirement in requirements:
        session.add(
            OpportunityRequirementModel(
                opportunity_id=opportunity.id,
                type=requirement["type"],
                skill_id=ids[requirement["skill_code"]] if requirement.get("skill_code") else None,
                min_level=requirement.get("min_level"),
                value=requirement.get("value"),
            )
        )

    codes = {skill_id: code for code, skill_id in ids.items()}
    existing: dict[tuple[Any, ...], OpportunityOutcomeModel] = {}
    for kept in outcome_rows:
        identity = {
            "type": kept.type,
            "condition": kept.condition,
            "program_id": str(kept.program_id) if kept.program_id else None,
            "subject": kept.subject,
            "skill_code": codes.get(kept.skill_id) if kept.skill_id else None,
            "next_opportunity_id": str(kept.next_opportunity_id) if kept.next_opportunity_id else None,
        }
        key = tuple(identity[name] for name in OUTCOME_IDENTITY)
        if key in existing:
            await session.delete(kept)  # a duplicate that should not have existed
        else:
            existing[key] = kept
    for outcome in outcomes:
        key = tuple(outcome.get(name) for name in OUTCOME_IDENTITY)
        row = existing.pop(key, None) or OpportunityOutcomeModel(opportunity_id=opportunity.id)
        row.type = outcome["type"]
        row.condition = outcome.get("condition")
        row.confirm_min_score = outcome.get("confirm_min_score")
        row.skill_id = ids[outcome["skill_code"]] if outcome.get("skill_code") else None
        row.level = outcome.get("level")
        row.program_id = _uuid(outcome.get("program_id"))
        row.subject = outcome.get("subject")
        row.points = outcome.get("points")
        row.next_opportunity_id = _uuid(outcome.get("next_opportunity_id"))
        session.add(row)
    for gone in existing.values():
        await session.delete(gone)
    await session.flush()


async def next_version_number(session: AsyncSession, opportunity: OpportunityModel) -> int:
    latest = await repository.latest_version(session, opportunity.id)
    return max(opportunity.current_version, latest.version if latest else 0) + 1


async def publish(
    session: AsyncSession,
    opportunity: OpportunityModel,
    version: OpportunityVersionModel,
    *,
    previous: Snapshot | None,
    now: datetime,
    origin: accompaniment.EventOrigin,
) -> bool:
    """Publishes a version. Returns True when an event was recorded.

    An event is recorded only when a record people could already see has changed:
    a brand-new record is in nobody's plan yet.
    """
    await apply_snapshot(session, opportunity, version.snapshot)
    version.status = VersionStatus.AUTO_PUBLISHED
    opportunity.status = OpportunityStatus.PUBLISHED
    opportunity.is_stale = False
    opportunity.verified_at = now
    opportunity.current_version = version.version
    await session.flush()

    changes = snapshots.diff(previous, version.snapshot) if previous is not None else {}
    if not changes or previous is None:
        return False
    await accompaniment.record_event(
        session,
        type=(
            accompaniment.EventType.DEADLINE_MOVED
            if snapshots.is_date_only(changes)
            else accompaniment.EventType.RULE_CHANGED
        ),
        origin=origin,
        opportunity_id=opportunity.id,
        payload={
            "title": opportunity.title,
            "url": opportunity.url,
            "version": version.version,
            "changes": changes,
            "program_ids": snapshots.affected_program_ids(previous, version.snapshot),
        },
    )
    return True
