"""The crawler: visit a source, extract records, check them, publish or quarantine."""

import logging
import uuid
from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession

from tnavigator.modules.accompaniment import interface as accompaniment
from tnavigator.modules.catalog.application import publishing
from tnavigator.modules.catalog.application.ports import (
    ExtractionError,
    Extractor,
    FetchError,
    PageFetcher,
    RobotsDisallowedError,
)
from tnavigator.modules.catalog.application.reading import find_organizations
from tnavigator.modules.catalog.domain import checks, pagetext
from tnavigator.modules.catalog.domain import snapshot as snapshots
from tnavigator.modules.catalog.domain.entities import CrawlReport, SourceNotFoundError
from tnavigator.modules.catalog.domain.extraction import (
    ExtractedOpportunity,
    ProgramRef,
    parse_extraction,
    title_key,
)
from tnavigator.modules.catalog.domain.values import CrawlStatus, OpportunityStatus, VersionStatus
from tnavigator.modules.catalog.infrastructure import repository
from tnavigator.modules.catalog.infrastructure.models import (
    OpportunityModel,
    OpportunityVersionModel,
    OrganizationModel,
    SourceModel,
)

logger = logging.getLogger(__name__)

# Text beyond this length is not sent to the model: a page that long is not a page about one thing.
MAX_PAGE_CHARS = 60_000


async def due_source_ids(session: AsyncSession, now: datetime) -> list[uuid.UUID]:
    return await repository.due_source_ids(session, now)


async def crawl_source(
    session: AsyncSession,
    source_id: uuid.UUID,
    *,
    fetcher: PageFetcher,
    extractor: Extractor,
    now: datetime,
) -> CrawlReport:
    """One visit of one source. Safe to repeat: an unchanged page changes nothing."""
    source = await session.get(SourceModel, source_id, with_for_update=True)
    if source is None:
        raise SourceNotFoundError
    organization = await session.get(OrganizationModel, source.organization_id)
    if organization is None:
        raise SourceNotFoundError
    existing = await repository.opportunities_of_source(session, source.id)

    try:
        html = await fetcher.fetch(source.url)
    except FetchError as error:
        status = CrawlStatus.ROBOTS_DISALLOWED if isinstance(error, RobotsDisallowedError) else CrawlStatus.FETCH_FAILED
        logger.warning("Source %s was not loaded: %s", source.url, error)
        # One failed load does not cast doubt on a record; a second one in a row does.
        if source.last_status in {CrawlStatus.FETCH_FAILED, CrawlStatus.ROBOTS_DISALLOWED}:
            for opportunity in existing:
                if opportunity.status == OpportunityStatus.PUBLISHED:
                    opportunity.is_stale = True
        return _finish(source, status, now)

    text = pagetext.visible_text(html)[:MAX_PAGE_CHARS]
    page_hash = pagetext.content_hash(text)
    if page_hash == source.content_hash:
        awaiting = await repository.opportunity_ids_awaiting_review(session, [o.id for o in existing])
        confirmed = [o for o in existing if o.status == OpportunityStatus.PUBLISHED and o.id not in awaiting]
        for opportunity in confirmed:
            opportunity.is_stale = False
            opportunity.verified_at = now
        return _finish(source, CrawlStatus.UNCHANGED, now, CrawlReport(CrawlStatus.UNCHANGED, unchanged=len(confirmed)))

    try:
        runs = []
        for _ in range(2):
            raw = await extractor.extract(
                text, source_url=source.url, source_kind=source.kind, organization=organization.name
            )
            runs.append({title_key(item.title): item for item in parse_extraction(raw)})
    except (ExtractionError, ValueError) as error:
        logger.warning("Extraction from %s failed: %s", source.url, error)
        # The hash is not stored, so the next visit tries again.
        return _finish(source, CrawlStatus.EXTRACTION_FAILED, now)

    first_run, second_run = runs
    by_title = {title_key(o.title): o for o in existing}
    published = quarantined = unchanged = events = 0
    for key in dict.fromkeys([*first_run, *second_run]):
        item = first_run.get(key) or second_run[key]
        other = second_run.get(key) if key in first_run else None
        outcome = await _process_item(
            session,
            source=source,
            organization=organization,
            by_title=by_title,
            item=item,
            other=other,
            page_text=text,
            now=now,
        )
        published += outcome == "published"
        quarantined += outcome == "quarantined"
        unchanged += outcome == "unchanged"
        events += outcome == "event"
    published += events

    source.content_hash = page_hash
    status = CrawlStatus.QUARANTINED if quarantined else CrawlStatus.OK
    return _finish(source, status, now, CrawlReport(status, published, quarantined, unchanged, events))


def _finish(source: SourceModel, status: CrawlStatus, now: datetime, report: CrawlReport | None = None) -> CrawlReport:
    source.last_status = status
    source.last_crawled_at = now
    return report or CrawlReport(status=status)


async def _resolve_programs(session: AsyncSession, item: ExtractedOpportunity) -> dict[ProgramRef, str]:
    """Programs named on the page that the catalog knows: an unambiguous organization and an exact program name."""
    resolved: dict[ProgramRef, str] = {}
    for ref in {o.program for o in item.outcomes if o.program is not None}:
        organizations = await find_organizations(session, ref.organization)
        if len(organizations) != 1:
            continue
        program = await repository.find_program(session, organizations[0].id, ref.name)
        if program is not None:
            resolved[ref] = str(program.id)
    return resolved


async def _process_item(
    session: AsyncSession,
    *,
    source: SourceModel,
    organization: OrganizationModel,
    by_title: dict[str, OpportunityModel],
    item: ExtractedOpportunity,
    other: ExtractedOpportunity | None,
    page_text: str,
    now: datetime,
) -> str:
    """Returns what happened to the record: unchanged, published, event (published with an event) or quarantined."""
    opportunity = by_title.get(title_key(item.title))
    is_published = opportunity is not None and opportunity.status == OpportunityStatus.PUBLISHED
    previous = await publishing.current_snapshot(session, opportunity) if opportunity and is_published else None

    siblings = await repository.opportunities_of_organization(session, organization.id)
    snapshot, unresolved = snapshots.build_snapshot(
        item,
        url=item.url or source.url,
        program_ids=await _resolve_programs(session, item),
        next_ids={title_key(o.title): str(o.id) for o in siblings},
    )
    report = checks.ChecksReport(
        grounding=checks.check_grounding(item, page_text),
        agreement=checks.check_agreement(item, other),
        sanity=checks.check_sanity(snapshot, previous, now.date()),
        provenance=checks.check_provenance(snapshot, source_url=source.url, verified_at=now),
        dropped=(*item.dropped, *unresolved),
    )

    if opportunity is not None and previous is not None and report.passed and not snapshots.diff(previous, snapshot):
        opportunity.is_stale = False
        opportunity.verified_at = now
        return "unchanged"

    if opportunity is None:
        opportunity = OpportunityModel(
            organization_id=organization.id,
            source_id=source.id,
            kind=item.kind,
            title=item.title,
            url=snapshot["url"],
            status=OpportunityStatus.PENDING,
        )
        session.add(opportunity)
        await session.flush()
        by_title[title_key(item.title)] = opportunity

    latest = await repository.latest_version(session, opportunity.id)
    if (
        not report.passed
        and latest is not None
        and latest.status == VersionStatus.QUARANTINED
        and not snapshots.diff(latest.snapshot, snapshot)
    ):
        return "quarantined"  # the same doubtful extraction is already waiting for a person

    version = OpportunityVersionModel(
        opportunity_id=opportunity.id,
        version=await publishing.next_version_number(session, opportunity),
        snapshot=snapshot,
        diff=snapshots.diff(previous, snapshot) if previous is not None else None,
        source_excerpt=checks.source_excerpt(item) or None,
        checks=report.as_dict(),
        status=VersionStatus.AUTO_PUBLISHED if report.passed else VersionStatus.QUARANTINED,
    )
    session.add(version)
    await session.flush()

    if not report.passed:
        if is_published:
            opportunity.is_stale = True
        return "quarantined"
    has_event = await publishing.publish(
        session, opportunity, version, previous=previous, now=now, origin=accompaniment.EventOrigin.CRAWLER
    )
    return "event" if has_event else "published"
