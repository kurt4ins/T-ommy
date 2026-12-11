"""The short list for the team: extractions that failed the automatic checks."""

import uuid
from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession

from tnavigator.modules.accompaniment import interface as accompaniment
from tnavigator.modules.catalog.application import publishing
from tnavigator.modules.catalog.domain.entities import (
    QuarantinedVersion,
    VersionNotFoundError,
    VersionNotQuarantinedError,
    VersionOutdatedError,
)
from tnavigator.modules.catalog.domain.values import OpportunityStatus, VersionStatus
from tnavigator.modules.catalog.infrastructure import repository
from tnavigator.modules.catalog.infrastructure.models import OpportunityModel, OpportunityVersionModel


async def list_quarantined(session: AsyncSession, *, limit: int = 100) -> list[QuarantinedVersion]:
    return [
        QuarantinedVersion(
            id=version.id,
            opportunity_id=opportunity.id,
            organization_name=organization_name,
            title=str(version.snapshot.get("title") or opportunity.title),
            source_url=source_url,
            version=version.version,
            is_new_record=opportunity.status != OpportunityStatus.PUBLISHED,
            snapshot=version.snapshot,
            diff=version.diff,
            checks=version.checks,
            source_excerpt=version.source_excerpt,
            created_at=version.created_at,
        )
        for version, opportunity, organization_name, source_url in await repository.quarantined_versions(
            session, limit=limit
        )
    ]


async def _quarantined(
    session: AsyncSession, version_id: uuid.UUID
) -> tuple[OpportunityVersionModel, OpportunityModel]:
    version = await session.get(OpportunityVersionModel, version_id, with_for_update=True)
    if version is None:
        raise VersionNotFoundError
    if version.status != VersionStatus.QUARANTINED:
        raise VersionNotQuarantinedError
    opportunity = await session.get(OpportunityModel, version.opportunity_id, with_for_update=True)
    if opportunity is None:
        raise VersionNotFoundError
    return version, opportunity


async def accept(session: AsyncSession, version_id: uuid.UUID, *, staff_user_id: uuid.UUID, now: datetime) -> None:
    """A person vouches for the extraction: it is published as if the checks had passed."""
    version, opportunity = await _quarantined(session, version_id)
    if version.version <= opportunity.current_version:
        raise VersionOutdatedError
    was_published = opportunity.status == OpportunityStatus.PUBLISHED
    previous = await publishing.current_snapshot(session, opportunity) if was_published else None
    version.checks = {**version.checks, "review": _review("accepted", staff_user_id, now)}
    await publishing.publish(
        session, opportunity, version, previous=previous, now=now, origin=accompaniment.EventOrigin.STAFF
    )


async def reject(session: AsyncSession, version_id: uuid.UUID, *, staff_user_id: uuid.UUID, now: datetime) -> None:
    """A person decides the extraction is wrong: what is published stays as it is."""
    version, opportunity = await _quarantined(session, version_id)
    version.status = VersionStatus.REJECTED
    version.checks = {**version.checks, "review": _review("rejected", staff_user_id, now)}
    await session.flush()
    if not await repository.opportunity_ids_awaiting_review(session, [opportunity.id]):
        opportunity.is_stale = False
    await session.flush()


def _review(decision: str, staff_user_id: uuid.UUID, now: datetime) -> dict[str, str]:
    return {"decision": decision, "by": str(staff_user_id), "at": now.isoformat()}
