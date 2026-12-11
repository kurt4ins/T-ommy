"""The staff's short list: extractions that failed the checks, accepted or rejected by a person."""

import uuid
from datetime import timedelta

from litestar import Litestar
from litestar.testing import AsyncTestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from tests.catalog.conftest import Neighbours
from tests.catalog.helpers import NOW, PAGE, SOURCE_URL, FakeExtractor, FakeFetcher, add_source, extraction, make_staff
from tnavigator.modules.catalog import interface as catalog
from tnavigator.modules.catalog.application.crawl import crawl_source
from tnavigator.modules.catalog.infrastructure.models import OpportunityModel, OpportunityVersionModel, SourceModel

type Client = AsyncTestClient[Litestar]

QUARANTINE = "/api/catalog/staff/quarantine"
MOVED_PAGE = PAGE.replace("до 15 января", "до 20 января")
# The model misread the new date: 21 is not on the page, so the extraction is quarantined.
MISREAD = extraction(deadline_on="2027-01-21")


async def sign_in(client: Client, session: AsyncSession, *, staff: bool) -> str:
    response = await client.post(
        "/api/accounts/register",
        json={"email": "team@example.com", "password": "correct horse battery", "age_confirmed": True, "consent": True},
    )
    user_id: str = response.json()["id"]
    if staff:
        await make_staff(session, user_id)
    return user_id


async def crawl(session: AsyncSession, source: SourceModel, page: str, answer: object, days: int = 0) -> None:
    await crawl_source(
        session, source.id, fetcher=FakeFetcher(page), extractor=FakeExtractor(answer), now=NOW + timedelta(days=days)
    )
    await session.commit()


async def published_then_quarantined(session: AsyncSession) -> SourceModel:
    source = await add_source(session)
    await crawl(session, source, PAGE, extraction())
    await crawl(session, source, MOVED_PAGE, MISREAD, days=1)
    return source


async def opportunity(session: AsyncSession) -> OpportunityModel:
    return (await session.scalars(select(OpportunityModel).execution_options(populate_existing=True))).one()


async def test_only_staff_see_the_list(client: Client, db_session: AsyncSession) -> None:
    assert (await client.get(QUARANTINE)).status_code == 401
    await sign_in(client, db_session, staff=False)
    assert (await client.get(QUARANTINE)).status_code == 403
    assert (await client.post(f"{QUARANTINE}/{uuid.uuid4()}/accept")).status_code == 403
    assert (await client.post(f"{QUARANTINE}/{uuid.uuid4()}/reject")).status_code == 403


async def test_list_shows_what_failed_and_why(client: Client, db_session: AsyncSession) -> None:
    await published_then_quarantined(db_session)
    await sign_in(client, db_session, staff=True)

    [item] = (await client.get(QUARANTINE)).json()

    assert item["title"] == "Школа анализа алгоритмов"
    assert item["organization_name"] == "Школа алгоритмов"
    assert item["source_url"] == SOURCE_URL
    assert (item["version"], item["is_new_record"]) == (2, False)
    assert item["diff"] == {"deadline_on": {"old": "2027-01-15", "new": "2027-01-21"}}
    assert item["snapshot"]["deadline_on"] == "2027-01-21"
    assert item["checks"]["grounding"] == {
        "passed": False,
        "problems": ["deadline_on: the quote is not on the page"],
    }
    assert item["checks"]["agreement"]["passed"] is True
    assert "6 часов в неделю" in item["source_excerpt"]


async def test_accept_publishes_the_extraction_and_tells_plans_about_the_change(
    client: Client, db_session: AsyncSession, neighbours: Neighbours
) -> None:
    await published_then_quarantined(db_session)
    staff_id = await sign_in(client, db_session, staff=True)
    [item] = (await client.get(QUARANTINE)).json()

    response = await client.post(f"{QUARANTINE}/{item['id']}/accept")

    assert response.status_code == 204
    assert (await client.get(QUARANTINE)).json() == []
    record = await opportunity(db_session)
    assert record.deadline_on is not None
    assert (record.deadline_on.isoformat(), record.current_version, record.is_stale) == ("2027-01-21", 2, False)
    version = await db_session.get(OpportunityVersionModel, uuid.UUID(item["id"]), populate_existing=True)
    assert version is not None
    assert version.status == "auto_published"
    assert (version.checks["review"]["decision"], version.checks["review"]["by"]) == ("accepted", staff_id)
    assert version.checks["grounding"]["passed"] is False  # what the automatic checks said is kept
    [event] = neighbours.events
    assert (event["type"], event["origin"], event["opportunity_id"]) == ("deadline_moved", "staff", record.id)
    assert event["payload"]["changes"] == {"deadline_on": {"old": "2027-01-15", "new": "2027-01-21"}}


async def test_reject_keeps_what_is_published_and_lifts_the_doubt(
    client: Client, db_session: AsyncSession, neighbours: Neighbours
) -> None:
    await published_then_quarantined(db_session)
    await sign_in(client, db_session, staff=True)
    [item] = (await client.get(QUARANTINE)).json()
    assert (await opportunity(db_session)).is_stale

    response = await client.post(f"{QUARANTINE}/{item['id']}/reject")

    assert response.status_code == 204
    assert (await client.get(QUARANTINE)).json() == []
    record = await opportunity(db_session)
    assert record.deadline_on is not None
    assert (record.deadline_on.isoformat(), record.current_version, record.is_stale) == ("2027-01-15", 1, False)
    version = await db_session.get(OpportunityVersionModel, uuid.UUID(item["id"]), populate_existing=True)
    assert version is not None
    assert (version.status, version.checks["review"]["decision"]) == ("rejected", "rejected")
    assert neighbours.events == []


async def test_accepting_a_new_record_publishes_it_without_an_event(
    client: Client, db_session: AsyncSession, neighbours: Neighbours
) -> None:
    source = await add_source(db_session)
    await crawl(db_session, source, PAGE, extraction(hours_per_week=7))
    await sign_in(client, db_session, staff=True)
    [item] = (await client.get(QUARANTINE)).json()
    assert (item["is_new_record"], item["diff"]) == (True, None)
    assert await catalog.search_opportunities(db_session, catalog.OpportunityFilter()) == []

    await client.post(f"{QUARANTINE}/{item['id']}/accept")

    [found] = await catalog.search_opportunities(db_session, catalog.OpportunityFilter())
    assert (found.hours_per_week, found.status) == (7, "published")
    assert neighbours.events == []


async def test_decision_is_made_once(client: Client, db_session: AsyncSession, neighbours: Neighbours) -> None:
    await published_then_quarantined(db_session)
    await sign_in(client, db_session, staff=True)
    [item] = (await client.get(QUARANTINE)).json()
    await client.post(f"{QUARANTINE}/{item['id']}/accept")

    for action in ("accept", "reject"):
        again = await client.post(f"{QUARANTINE}/{item['id']}/{action}")
        assert (again.status_code, again.json()["code"]) == (409, "version_not_quarantined")
    assert len(neighbours.events) == 1
    missing = await client.post(f"{QUARANTINE}/{uuid.uuid4()}/accept")
    assert (missing.status_code, missing.json()["code"]) == (404, "version_not_found")


async def test_quarantined_extraction_older_than_what_is_published_can_only_be_rejected(
    client: Client, db_session: AsyncSession
) -> None:
    source = await published_then_quarantined(db_session)
    fixed = extraction(deadline_on="2027-01-20", evidence={"deadline_on": "Регистрация до 20 января 2027 года"})
    await crawl(db_session, source, MOVED_PAGE + "<p>.</p>", fixed, days=2)  # version 3 is published by itself
    await sign_in(client, db_session, staff=True)
    [item] = (await client.get(QUARANTINE)).json()
    assert item["version"] == 2

    outdated = await client.post(f"{QUARANTINE}/{item['id']}/accept")

    assert (outdated.status_code, outdated.json()["code"]) == (409, "version_outdated")
    assert (await client.post(f"{QUARANTINE}/{item['id']}/reject")).status_code == 204
    record = await opportunity(db_session)
    assert record.deadline_on is not None
    assert (record.deadline_on.isoformat(), record.current_version, record.is_stale) == ("2027-01-20", 3, False)
