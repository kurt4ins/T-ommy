"""A university's document on olympiad benefits links olympiads of the catalog to its programs."""

# ruff: noqa: E501 - rows of the document are kept on one line, as they are written there

from datetime import timedelta
from typing import Any

import pytest
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from tests.catalog.conftest import Neighbours
from tests.catalog.helpers import NOW, FakeExtractor, FakeFetcher
from tnavigator.modules.catalog import interface as catalog
from tnavigator.modules.catalog.application.crawl import crawl_source
from tnavigator.modules.catalog.domain import benefits
from tnavigator.modules.catalog.domain.entities import CrawlReport
from tnavigator.modules.catalog.infrastructure.models import (
    OpportunityOutcomeModel,
    OpportunityVersionModel,
    SourceModel,
)

DOC_URL = "https://ba.hse.ru/mirror/pubs/share/1170753560"
ROW_SE = "Программная инженерия Высшая проба информатика 75 и более Право на 100 баллов информатика Победителям и призерам 11 класс"
ROW_AMI = "Прикладная математика и информатика Высшая проба информатика Прием без вступительных испытаний Победителям 11 класс"
DOCUMENT = f"<html><body><h1>Особые права</h1><table><tr><td>{ROW_SE}</td></tr><tr><td>{ROW_AMI}</td></tr></table></body></html>"


def row(program: str = "Программная инженерия", **changes: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "olympiad": "Высшая проба",
        "profile": "информатика",
        "program": program,
        "type": "exam_100",
        "condition": "prize_winner",
        "subject": "informatics",
        "confirm_min_score": 75,
        "quote": ROW_SE,
    }
    return {**base, **changes}


BVI = row(
    "Прикладная математика и информатика",
    type="admission_without_exams",
    condition="winner",
    subject=None,
    confirm_min_score=None,
    quote=ROW_AMI,
)


async def benefits_source(session: AsyncSession) -> SourceModel:
    """The fixture catalog as it was before any benefit document was read: no outcome names a program."""
    await catalog.load_fixture_catalog(session)
    await session.execute(delete(OpportunityOutcomeModel).where(OpportunityOutcomeModel.program_id.is_not(None)))
    source = (await session.scalars(select(SourceModel).where(SourceModel.url == DOC_URL))).one()
    await session.commit()
    return source


async def crawl(
    session: AsyncSession, source: SourceModel, *answers: object, page: str = DOCUMENT, days: int = 0
) -> CrawlReport:
    report = await crawl_source(
        session, source.id, fetcher=FakeFetcher(page), extractor=FakeExtractor(*answers), now=NOW + timedelta(days=days)
    )
    await session.commit()
    return report


async def olympiad(session: AsyncSession, profile: str = "информатика") -> catalog.Opportunity:
    [found] = await catalog.search_opportunities(session, catalog.OpportunityFilter(text=f"высшая проба»: {profile}"))
    return found


async def linked(session: AsyncSession) -> list[tuple[str, str, str | None, int | None, str]]:
    programs = {p.id: p.name for p in await catalog.search_programs(session)}
    record = await olympiad(session)
    return sorted(
        (o.type, str(o.condition), o.subject, o.confirm_min_score, programs[o.program_id])
        for o in record.outcomes
        if o.program_id
    )


async def test_rows_confirmed_by_the_document_link_the_olympiad_to_programs(
    db_session: AsyncSession, neighbours: Neighbours
) -> None:
    source = await benefits_source(db_session)
    before = await olympiad(db_session)

    report = await crawl(db_session, source, {"benefits": [row(), BVI]})

    assert report == CrawlReport(status="ok", published=1, events=1)
    assert await linked(db_session) == [
        ("admission_without_exams", "winner", None, None, "Прикладная математика и информатика"),
        ("exam_100", "prize_winner", "informatics", 75, "Программная инженерия"),
    ]
    after = await olympiad(db_session)
    assert {o.id for o in before.outcomes} <= {o.id for o in after.outcomes}  # what the record had stays
    assert (after.deadline_on, after.title) == (before.deadline_on, before.title)
    assert [o for o in (await olympiad(db_session, "математика")).outcomes if o.program_id] == []
    [event] = neighbours.events
    assert (event["type"], event["origin"], event["opportunity_id"]) == ("rule_changed", "crawler", after.id)
    assert len(event["payload"]["program_ids"]) == 2
    version = (
        await db_session.scalars(select(OpportunityVersionModel).where(OpportunityVersionModel.version == 2))
    ).one()
    assert (version.status, version.source_excerpt) == ("auto_published", f"{ROW_SE}\n{ROW_AMI}")


@pytest.mark.parametrize(
    ("answers", "check", "problem"),
    [
        (
            ({"benefits": [row(quote="Высшая проба информатика 75 и более Право на 100 баллов")]},),
            "grounding",
            "program 'Программная инженерия' is not in the quote",
        ),
        (({"benefits": [row(confirm_min_score=85)]},), "grounding", "[85] not in the quote"),
        (({"benefits": [row(quote=ROW_SE.replace("75", "70"))]},), "grounding", "the quote is not on the page"),
        (
            ({"benefits": [row()]}, {"benefits": [row(confirm_min_score=None)]}),
            "agreement",
            "runs disagree on confirm_min_score (75 vs None)",
        ),
        (({"benefits": [row()]}, {"benefits": []}), "agreement", "the other run did not find this row"),
    ],
)
async def test_row_the_document_does_not_literally_confirm_waits_for_a_person(
    db_session: AsyncSession, neighbours: Neighbours, answers: tuple[object, ...], check: str, problem: str
) -> None:
    source = await benefits_source(db_session)

    report = await crawl(db_session, source, *answers)

    assert report == CrawlReport(status="quarantined", quarantined=1)
    assert await linked(db_session) == []
    assert (await olympiad(db_session)).is_stale
    version = (
        await db_session.scalars(select(OpportunityVersionModel).where(OpportunityVersionModel.version == 2))
    ).one()
    assert version.status == "quarantined"
    assert any(problem in p for p in version.checks[check]["problems"])
    assert neighbours.events == []


async def test_document_is_the_authority_on_its_own_programs_and_the_olympiad_page_does_not_withdraw_links(
    db_session: AsyncSession, neighbours: Neighbours
) -> None:
    source = await benefits_source(db_session)
    await crawl(db_session, source, {"benefits": [row(), BVI]})

    same = await crawl(db_session, source, {"benefits": [row(), BVI]}, page=DOCUMENT + "<p>.</p>", days=1)
    assert same == CrawlReport(status="ok", unchanged=1)

    shorter = DOCUMENT.replace(f"<tr><td>{ROW_AMI}</td></tr>", "")
    report = await crawl(db_session, source, {"benefits": [row()]}, page=shorter, days=2)
    assert report == CrawlReport(status="ok", published=1, events=1)
    assert await linked(db_session) == [("exam_100", "prize_winner", "informatics", 75, "Программная инженерия")]
    assert len(neighbours.events) == 2


async def test_rows_about_unknown_olympiads_or_programs_and_shapeless_answers_change_nothing(
    db_session: AsyncSession,
) -> None:
    source = await benefits_source(db_session)
    unknown = [row(olympiad="Турнир городов"), row("Философия"), row(profile="проба")]  # the last fits two records

    assert await crawl(db_session, source, {"benefits": unknown}) == CrawlReport(status="ok")
    assert await linked(db_session) == []
    assert (
        await crawl(db_session, source, {"opportunities": []}, page=DOCUMENT + "<p>.</p>")
    ).status == "extraction_failed"


def test_only_winner_and_prize_winner_rights_from_the_closed_lists_are_read() -> None:
    rows, dropped = benefits.parse_benefits(
        {
            "benefits": [
                row(),
                row(),  # a repeated row counts once
                row(type="extra_points"),
                row(condition="participation"),
                row(subject=None),
                row(subject="astrology"),
                row(confirm_min_score="75"),
                row(program=" "),
                "строка",
            ]
        }
    )
    assert [r.label for r in rows] == ["Высшая проба (информатика) -> Программная инженерия: exam_100"]
    assert len(dropped) == 7
