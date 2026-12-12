"""The crawler end to end on a real database, with a fake site and a fake model."""

from datetime import timedelta
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from tests.catalog.conftest import Neighbours
from tests.catalog.helpers import NOW, PAGE, SOURCE_URL, FakeExtractor, FakeFetcher, add_program, add_source, extraction
from tnavigator.modules.catalog import interface as catalog
from tnavigator.modules.catalog.application.crawl import crawl_source, due_source_ids
from tnavigator.modules.catalog.application.ports import ExtractionError, FetchError, RobotsDisallowedError
from tnavigator.modules.catalog.domain.entities import CrawlReport, SourceNotFoundError
from tnavigator.modules.catalog.infrastructure.models import (
    OpportunityModel,
    OpportunityVersionModel,
    OrganizationModel,
    SourceModel,
)

LATER = NOW + timedelta(days=1)


async def crawl(
    session: AsyncSession,
    source: SourceModel,
    *,
    page: str | FetchError = PAGE,
    answers: tuple[object, ...] = (),
    now: Any = NOW,
) -> tuple[CrawlReport, FakeExtractor]:
    extractor = FakeExtractor(*answers)
    report = await crawl_source(session, source.id, fetcher=FakeFetcher(page), extractor=extractor, now=now)
    await session.commit()
    return report, extractor


async def the_opportunity(session: AsyncSession) -> OpportunityModel:
    return (await session.scalars(select(OpportunityModel).execution_options(populate_existing=True))).one()


async def versions(session: AsyncSession) -> list[OpportunityVersionModel]:
    return list(await session.scalars(select(OpportunityVersionModel).order_by(OpportunityVersionModel.version)))


async def published(session: AsyncSession) -> list[catalog.Opportunity]:
    return await catalog.search_opportunities(session, catalog.OpportunityFilter())


async def test_record_that_passes_all_checks_is_published_by_itself(
    db_session: AsyncSession, neighbours: Neighbours
) -> None:
    source = await add_source(db_session)

    report, extractor = await crawl(db_session, source)

    assert report == CrawlReport(status="ok", published=1)
    assert extractor.calls == 2  # two independent runs
    [found] = await published(db_session)
    assert found.title == "Школа анализа алгоритмов"
    assert found.organization_name == "Школа алгоритмов"
    assert found.url == SOURCE_URL  # the page gave no link of its own: the source is the link
    assert (found.grade_min, found.grade_max, found.price, found.hours_per_week) == (9, 11, 0, 6)
    assert found.deadline_on is not None
    assert found.deadline_on.isoformat() == "2027-01-15"
    assert found.verified_at == NOW
    assert not found.is_stale
    assert [(r.type, r.value) for r in found.requirements] == [("grade", {"min": 9, "max": 11})]
    assert sorted((o.type, o.skill_code, o.level) for o in found.outcomes) == [
        ("certificate", None, None),
        ("skill", "algorithms", 2),
    ]
    [version] = await versions(db_session)
    assert (version.version, version.status, version.diff) == (1, "auto_published", None)
    assert version.checks["passed"] is True
    assert "Регистрация до 15 января 2027 года" in (version.source_excerpt or "")
    assert neighbours.events == []  # a new record is in nobody's plan
    assert (source.last_status, source.last_crawled_at) == ("ok", NOW)


async def test_unchanged_page_is_not_sent_to_the_model_again(db_session: AsyncSession, neighbours: Neighbours) -> None:
    source = await add_source(db_session)
    await crawl(db_session, source)
    reloaded = PAGE.replace("changes-every-load", "another-token")

    report, extractor = await crawl(db_session, source, page=reloaded, now=LATER)

    assert report == CrawlReport(status="unchanged", unchanged=1)
    assert extractor.calls == 0
    assert (await the_opportunity(db_session)).verified_at == LATER  # checked again, still true
    assert len(await versions(db_session)) == 1
    assert neighbours.events == []


async def test_moved_deadline_of_a_published_record_makes_an_event(
    db_session: AsyncSession, neighbours: Neighbours
) -> None:
    source = await add_source(db_session)
    await crawl(db_session, source)
    page = PAGE.replace("до 15 января", "до 20 января")
    answer = extraction(deadline_on="2027-01-20", evidence={"deadline_on": "Регистрация до 20 января 2027 года"})

    report, _ = await crawl(db_session, source, page=page, answers=(answer,), now=LATER)

    assert report == CrawlReport(status="ok", published=1, events=1)
    opportunity = await the_opportunity(db_session)
    assert (opportunity.deadline_on.isoformat() if opportunity.deadline_on else None) == "2027-01-20"
    assert (opportunity.current_version, opportunity.verified_at) == (2, LATER)
    assert [v.status for v in await versions(db_session)] == ["auto_published", "auto_published"]
    changes = {"deadline_on": {"old": "2027-01-15", "new": "2027-01-20"}}
    assert (await versions(db_session))[1].diff == changes
    [event] = neighbours.events
    assert (event["type"], event["origin"], event["opportunity_id"]) == ("deadline_moved", "crawler", opportunity.id)
    assert event["payload"] == {
        "title": "Школа анализа алгоритмов",
        "url": SOURCE_URL,
        "version": 2,
        "changes": changes,
        "program_ids": [],
    }


async def test_changed_conditions_make_a_rule_changed_event(db_session: AsyncSession, neighbours: Neighbours) -> None:
    source = await add_source(db_session)
    await crawl(db_session, source)
    page = PAGE.replace("6 часов в неделю", "8 часов в неделю")
    answer = extraction(hours_per_week=8, evidence={"hours_per_week": "8 часов в неделю"})

    await crawl(db_session, source, page=page, answers=(answer,), now=LATER)

    [event] = neighbours.events
    assert event["type"] == "rule_changed"
    assert event["payload"]["changes"] == {"hours_per_week": {"old": 6, "new": 8}}


async def test_changed_page_with_the_same_facts_changes_nothing(
    db_session: AsyncSession, neighbours: Neighbours
) -> None:
    source = await add_source(db_session)
    await crawl(db_session, source)

    report, extractor = await crawl(
        db_session, source, page=PAGE.replace("</body>", "<p>Новость дня</p></body>"), now=LATER
    )

    assert report == CrawlReport(status="ok", unchanged=1)
    assert extractor.calls == 2
    assert len(await versions(db_session)) == 1
    assert neighbours.events == []
    assert (await the_opportunity(db_session)).verified_at == LATER


@pytest.mark.parametrize(
    ("answers", "failed_check"),
    [
        ((extraction(deadline_on="2027-01-25"),), "grounding"),  # a date that is not on the page
        ((extraction(), extraction(hours_per_week=None)), "agreement"),  # the runs disagree
        ((extraction(), {"opportunities": []}), "agreement"),  # the second run found nothing
        ((extraction(grade_max=12, evidence={"grade_max": "30 апреля 2027 года, 6 часов"}),), "sanity"),
    ],
)
async def test_new_record_that_fails_a_check_is_quarantined_and_not_shown(
    db_session: AsyncSession, neighbours: Neighbours, answers: tuple[object, ...], failed_check: str
) -> None:
    source = await add_source(db_session)
    if failed_check == "sanity":  # make "12" literally present so that only the sanity rule objects
        answers = (extraction(grade_max=12, evidence={"grade_max": "12 мест"}),)
    page = PAGE.replace("</body>", "<p>12 мест</p></body>")

    report, _ = await crawl(db_session, source, page=page, answers=answers)

    assert report == CrawlReport(status="quarantined", quarantined=1)
    assert await published(db_session) == []
    assert (await the_opportunity(db_session)).status == "pending"
    [version] = await versions(db_session)
    assert version.status == "quarantined"
    assert version.checks["passed"] is False
    assert [
        name for name in ("grounding", "agreement", "sanity", "provenance") if not version.checks[name]["passed"]
    ] == [failed_check]
    assert neighbours.events == []
    assert source.last_status == "quarantined"


async def test_failed_extraction_keeps_the_published_version_and_marks_it_as_being_clarified(
    db_session: AsyncSession, neighbours: Neighbours
) -> None:
    source = await add_source(db_session)
    await crawl(db_session, source)
    page = PAGE.replace("до 15 января 2027", "до 15 января 2028")
    jumped = extraction(deadline_on="2028-01-15", evidence={"deadline_on": "Регистрация до 15 января 2028 года"})

    report, _ = await crawl(db_session, source, page=page, answers=(jumped,), now=LATER)

    assert report == CrawlReport(status="quarantined", quarantined=1)
    [found] = await published(db_session)
    assert found.deadline_on is not None
    assert found.deadline_on.isoformat() == "2027-01-15"  # the previous version stays
    assert found.is_stale
    assert found.verified_at == NOW
    quarantined = (await versions(db_session))[1]
    assert quarantined.status == "quarantined"
    assert quarantined.diff == {"deadline_on": {"old": "2027-01-15", "new": "2028-01-15"}}
    assert quarantined.checks["sanity"]["problems"] == [
        "deadline_on: 2028-01-15 is outside the current academic cycle",
        "deadline_on is later than ends_on",
        "deadline_on moved by 365 days: looks like another year",
    ]
    assert neighbours.events == []

    # The page stays the same: nothing new is extracted, and the doubt is not lifted by itself.
    report, extractor = await crawl(db_session, source, page=page, now=LATER + timedelta(days=1))
    assert (report.status, extractor.calls) == ("unchanged", 0)
    opportunity = await the_opportunity(db_session)
    assert opportunity.is_stale
    assert opportunity.verified_at == NOW


async def test_same_doubtful_extraction_is_not_queued_twice(db_session: AsyncSession) -> None:
    source = await add_source(db_session)
    wrong = extraction(deadline_on="2027-01-25")
    await crawl(db_session, source, answers=(wrong,))

    await crawl(db_session, source, page=PAGE.replace("</body>", "<p>Новость</p></body>"), answers=(wrong,), now=LATER)

    assert len(await versions(db_session)) == 1


async def test_correct_extraction_after_a_quarantine_publishes_and_lifts_the_doubt(
    db_session: AsyncSession, neighbours: Neighbours
) -> None:
    source = await add_source(db_session)
    await crawl(db_session, source)
    page = PAGE.replace("до 15 января", "до 20 января")
    await crawl(db_session, source, page=page, answers=(extraction(deadline_on="2027-01-21"),), now=LATER)
    assert (await the_opportunity(db_session)).is_stale

    fixed = extraction(deadline_on="2027-01-20", evidence={"deadline_on": "Регистрация до 20 января 2027 года"})
    await crawl(db_session, source, page=page + "<!-- -->" + "<p>.</p>", answers=(fixed,), now=LATER)

    opportunity = await the_opportunity(db_session)
    assert (opportunity.is_stale, opportunity.current_version) == (False, 3)
    assert [v.status for v in await versions(db_session)] == ["auto_published", "quarantined", "auto_published"]
    assert [e["type"] for e in neighbours.events] == ["deadline_moved"]


async def test_one_failed_load_changes_nothing_and_a_second_in_a_row_marks_records(db_session: AsyncSession) -> None:
    source = await add_source(db_session)
    await crawl(db_session, source)

    report, extractor = await crawl(db_session, source, page=FetchError("timeout"), now=LATER)
    assert (report.status, extractor.calls) == ("fetch_failed", 0)
    opportunity = await the_opportunity(db_session)
    assert (opportunity.status, opportunity.is_stale) == ("published", False)

    await crawl(db_session, source, page=FetchError("timeout"), now=LATER)
    opportunity = await the_opportunity(db_session)
    assert (opportunity.status, opportunity.is_stale) == ("published", True)  # still shown, as "being clarified"

    report, _ = await crawl(db_session, source, now=LATER)  # the site is back with the same page
    assert report.status == "unchanged"
    assert not (await the_opportunity(db_session)).is_stale


async def test_page_closed_by_robots_is_not_read(db_session: AsyncSession) -> None:
    source = await add_source(db_session)

    report, extractor = await crawl(db_session, source, page=RobotsDisallowedError("closed"))

    assert (report.status, extractor.calls, source.last_status) == ("robots_disallowed", 0, "robots_disallowed")


@pytest.mark.parametrize("answer", [ExtractionError("no answer"), {"items": []}, "not json"])
async def test_unusable_answer_of_the_model_is_retried_on_the_next_visit(
    db_session: AsyncSession, answer: object
) -> None:
    source = await add_source(db_session)

    report, _ = await crawl(db_session, source, answers=(answer,))

    assert report.status == "extraction_failed"
    assert source.content_hash is None
    report, _ = await crawl(db_session, source, now=LATER)
    assert report == CrawlReport(status="ok", published=1)


async def test_outcome_keeps_its_row_when_only_its_details_change(db_session: AsyncSession) -> None:
    """Plans refer to outcomes by id, so a changed confirmation score must not replace the row."""
    source = await add_source(db_session)
    organization = (await db_session.scalars(select(OrganizationModel))).one()
    organization.aliases = ["шаа"]
    program = await add_program(db_session, organization.id, "Программная инженерия")
    page = PAGE.replace(
        "</body>",
        "<p>Призёры получают 100 баллов по информатике при ЕГЭ от 75 баллов.</p><p>Теперь от 80 баллов.</p></body>",
    )

    def benefit(score: int, quote: str) -> dict[str, Any]:
        return {
            "type": "exam_100",
            "condition": "prize_winner",
            "subject": "informatics",
            "confirm_min_score": score,
            "program": {"organization": "ШАА", "name": "программная инженерия"},
            "quote": quote,
        }

    first = extraction(outcomes=[benefit(75, "Призёры получают 100 баллов по информатике при ЕГЭ от 75 баллов.")])
    await crawl(db_session, source, page=page, answers=(first,))
    [before] = (await published(db_session))[0].outcomes
    assert (before.program_id, before.subject, before.confirm_min_score) == (program.id, "informatics", 75)

    second = extraction(
        outcomes=[
            benefit(80, "Призёры получают 100 баллов по информатике при ЕГЭ от 75 баллов.\nТеперь от 80 баллов."),
        ]
    )
    await crawl(db_session, source, page=page + "<p>.</p>", answers=(second,), now=LATER)

    [after] = (await published(db_session))[0].outcomes
    assert (after.id, after.confirm_min_score) == (before.id, 80)


async def test_benefit_for_a_program_the_catalog_does_not_know_is_left_out(db_session: AsyncSession) -> None:
    source = await add_source(db_session)
    benefit = {
        "type": "admission_without_exams",
        "condition": "winner",
        "program": {"organization": "Неизвестный вуз", "name": "Физика"},
        "quote": "Выпускники получают сертификат.",
    }

    await crawl(db_session, source, answers=(extraction(outcomes=[benefit]),))

    [found] = await published(db_session)
    assert found.outcomes == ()
    [version] = await versions(db_session)
    assert version.checks["dropped"] == ["outcome: program 'Неизвестный вуз' / 'Физика' is not in the catalog"]


async def test_unknown_source_is_an_error(db_session: AsyncSession) -> None:
    source = await add_source(db_session)
    await db_session.delete(source)
    await db_session.flush()
    with pytest.raises(SourceNotFoundError):
        await crawl_source(db_session, source.id, fetcher=FakeFetcher(), extractor=FakeExtractor(), now=NOW)


async def test_sources_become_due_when_their_interval_passes_and_program_pages_are_not_crawled(
    db_session: AsyncSession,
) -> None:
    never = await add_source(db_session, url="https://a.example/1", organization="А")
    fresh = await add_source(db_session, url="https://a.example/2", organization="Б", last_crawled_at=NOW)
    old = await add_source(
        db_session, url="https://a.example/3", organization="В", last_crawled_at=NOW - timedelta(hours=25)
    )
    await add_source(db_session, url="https://a.example/4", organization="Г", kind="programs")

    assert await due_source_ids(db_session, NOW) == [never.id, old.id]
    assert await due_source_ids(db_session, NOW + timedelta(hours=24)) == [never.id, old.id, fresh.id]
