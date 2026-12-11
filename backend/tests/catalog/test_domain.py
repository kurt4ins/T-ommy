"""Pure rules of the catalog: page text, parsing a model's answer, the four checks, differences, feed order."""

import uuid
from datetime import UTC, date, datetime
from typing import Any

import pytest

from tests.catalog.helpers import PAGE, extraction
from tnavigator.modules.catalog.domain import checks, pagetext, snapshot
from tnavigator.modules.catalog.domain.entities import Opportunity
from tnavigator.modules.catalog.domain.extraction import ExtractedOpportunity, ProgramRef, parse_extraction
from tnavigator.modules.catalog.domain.feed import arrange_feed
from tnavigator.modules.catalog.domain.values import OpportunityKind, OpportunityStatus

TEXT = pagetext.visible_text(PAGE)
TODAY = date(2026, 12, 11)
VERIFIED = datetime(2026, 12, 11, tzinfo=UTC)


def parsed(**changes: Any) -> ExtractedOpportunity:
    return parse_extraction(extraction(**changes))[0]


def snap(item: ExtractedOpportunity, **refs: Any) -> snapshot.Snapshot:
    return snapshot.build_snapshot(item, url="https://courses.example/a", program_ids={}, next_ids={}, **refs)[0]


# Page text -------------------------------------------------------------------------------------


def test_visible_text_drops_scripts_and_markup() -> None:
    assert "changes-every-load" not in TEXT
    assert "Курсы" not in TEXT  # the <title> is not what a person reads on the page
    assert "Регистрация до 15 января 2027 года." in TEXT.split("\n")


def test_hash_ignores_what_a_person_does_not_see() -> None:
    reloaded = PAGE.replace("changes-every-load", "another-token")
    assert pagetext.content_hash(pagetext.visible_text(reloaded)) == pagetext.content_hash(TEXT)
    moved = PAGE.replace("15 января", "20 января")
    assert pagetext.content_hash(pagetext.visible_text(moved)) != pagetext.content_hash(TEXT)


# Parsing ---------------------------------------------------------------------------------------


def test_answer_is_parsed_into_the_unified_format() -> None:
    item = parsed()
    assert item.title == "Школа анализа алгоритмов"
    assert item.kind is OpportunityKind.COURSE
    assert (item.grade_min, item.grade_max, item.price, item.hours_per_week) == (9, 11, 0, 6)
    assert item.deadline_on == date(2027, 1, 15)
    assert [r.value for r in item.requirements] == [{"min": 9, "max": 11}]
    assert [o.type for o in item.outcomes] == ["certificate", "skill"]
    assert item.dropped == ()


def test_what_does_not_fit_the_closed_lists_is_dropped_and_reported() -> None:
    item = parsed(
        requirements=[
            {"type": "motivation_letter", "quote": "x"},
            {"type": "skill", "skill_code": "juggling", "min_level": 1, "quote": "x"},
            {"type": "skill", "skill_code": "python", "min_level": 7, "quote": "x"},
            {"type": "money", "value": {"comment": "дорого"}, "quote": "x"},
        ],
        outcomes=[
            {"type": "glory", "quote": "x"},
            {"type": "exam_100", "condition": "prize_winner", "quote": "x"},
            {"type": "exam_100", "condition": "prize_winner", "subject": "astrology", "quote": "x"},
            {"type": "extra_points", "quote": "x"},
            {"type": "certificate", "condition": "lucky", "quote": "x"},
        ],
        format="hybrid",
        price="дорого",
        starts_on="скоро",
    )
    assert item.requirements == ()
    assert item.outcomes == ()
    assert (item.format, item.price, item.starts_on) == (None, None, None)
    assert len(item.dropped) == 12


def test_records_without_title_or_known_kind_are_skipped_and_titles_are_unique() -> None:
    raw = extraction()
    first = raw["opportunities"][0]
    raw["opportunities"] += [
        {**first, "title": " "},
        {**first, "kind": "party"},
        {**first, "title": "ШКОЛА  анализа алгоритмов"},
    ]
    assert len(parse_extraction(raw)) == 1


@pytest.mark.parametrize("raw", [None, [], {"items": []}, {"opportunities": "none"}])
def test_shapeless_answer_is_an_error(raw: object) -> None:
    with pytest.raises(ValueError, match="opportunities"):
        parse_extraction(raw)


# Check 1: grounding ----------------------------------------------------------------------------


def test_grounded_record_passes() -> None:
    assert checks.check_grounding(parsed(), TEXT) == checks.CheckResult(passed=True)


@pytest.mark.parametrize(
    ("changes", "problem"),
    [
        ({"title": "Школа алгоритмов и структур"}, "title: not on the page"),
        ({"deadline_on": "2027-01-16"}, "deadline_on: 2027-01-16 not in the quote"),
        ({"deadline_on": "2028-01-15"}, "deadline_on: 2028-01-15 not in the quote"),
        ({"hours_per_week": 8}, "hours_per_week: [8] not in the quote"),
        ({"price": 500}, "price: [500] not in the quote"),
        ({"evidence": {"price": "Курс стоит 0 рублей"}}, "price: the quote is not on the page"),
        ({"hours_total": 72}, "hours_total: no quote from the page"),
        (
            {"requirements": [{"type": "grade", "value": {"min": 8, "max": 11}, "quote": "для учеников 9–11 классов"}]},
            "requirement 1 (grade): [8] not in the quote",
        ),
        (
            {"outcomes": [{"type": "certificate", "quote": "Каждый получает диплом"}]},
            "outcome 1 (certificate): the quote is not on the page",
        ),
        (
            {"outcomes": [{"type": "extra_points", "points": 5, "quote": "Выпускники получают сертификат."}]},
            "outcome 1 (extra_points): [5] not in the quote",
        ),
    ],
)
def test_value_that_is_not_literally_on_the_page_fails(changes: dict[str, Any], problem: str) -> None:
    result = checks.check_grounding(parsed(**changes), TEXT)
    assert not result.passed
    assert problem in result.problems


@pytest.mark.parametrize(
    ("value", "text", "found"),
    [
        (date(2027, 1, 15), "Регистрация до 15 января 2027 года", True),
        (date(2027, 2, 5), "5 – 15 февраля 2027 года", True),
        (date(2027, 2, 15), "5 – 15 февраля 2027 года", True),
        (date(2026, 9, 25), "1 тур: 25 сентября – 11 октября 2026 года", True),
        (date(2027, 1, 15), "до 15.01.2027", True),
        (date(2027, 1, 15), "до 15.01", True),
        (date(2027, 1, 15), "2027-01-15", True),
        (date(2027, 5, 3), "3 мая", True),
        (date(2027, 1, 15), "Регистрация до 15 января 2026 года", False),
        (date(2027, 1, 15), "Регистрация до 25 января 2027 года", False),
        (date(2027, 1, 15), "15 февраля 2027 года", False),
        (date(2027, 1, 15), "в январе 2027 года", False),
    ],
)
def test_dates_are_recognised_as_written_in_russian_pages(value: date, text: str, found: bool) -> None:
    assert checks.date_in_text(value, text) is found


def test_numbers_with_thousand_separators() -> None:
    assert checks.numbers_in("649 000 ₽ в год, 2 семестра") == {649000, 2}


# Check 2: agreement ----------------------------------------------------------------------------


def test_two_runs_with_the_same_values_agree_even_if_quotes_differ() -> None:
    other = parsed(evidence={"price": "Бесплатный"})
    assert checks.check_agreement(parsed(), other).passed


def test_runs_that_differ_or_a_missing_second_run_fail() -> None:
    result = checks.check_agreement(parsed(), parsed(deadline_on="2027-01-20"))
    assert result.problems == ("deadline_on: runs disagree ('2027-01-15' vs '2027-01-20')",)
    assert not checks.check_agreement(parsed(), None).passed


# Check 3: sanity -------------------------------------------------------------------------------


def test_sane_record_passes() -> None:
    assert checks.check_sanity(snap(parsed()), None, TODAY).passed


def test_academic_cycle_runs_from_september() -> None:
    assert checks.academic_cycle_window(date(2026, 12, 11)) == (date(2026, 6, 1), date(2027, 12, 31))
    assert checks.academic_cycle_window(date(2027, 3, 1)) == (date(2026, 6, 1), date(2027, 12, 31))
    assert checks.academic_cycle_window(date(2027, 9, 1)) == (date(2027, 6, 1), date(2028, 12, 31))


@pytest.mark.parametrize(
    ("changes", "problem"),
    [
        ({"deadline_on": "2025-01-15"}, "deadline_on: 2025-01-15 is outside the current academic cycle"),
        ({"ends_on": "2028-04-30"}, "ends_on: 2028-04-30 is outside the current academic cycle"),
        ({"starts_on": "2027-05-01"}, "starts_on is later than ends_on"),
        ({"deadline_on": "2027-05-01"}, "deadline_on is later than ends_on"),
        ({"grade_max": 12}, "grade_max: 12 is outside 1..11"),
        ({"grade_min": 11, "grade_max": 9}, "grade_min is greater than grade_max"),
        ({"hours_per_week": 90}, "hours_per_week: 90 is outside 1..60"),
        ({"price": -5}, "price: -5 is outside 0..5000000"),
        (
            {"outcomes": [{"type": "exam_100", "subject": "math", "confirm_min_score": 175, "quote": "x"}]},
            "outcome exam_100.confirm_min_score: 175 is outside 0..100",
        ),
        (
            {"outcomes": [{"type": "extra_points", "points": 50, "quote": "x"}]},
            "outcome extra_points.points: 50 is outside 1..10",
        ),
        (
            {"requirements": [{"type": "result", "value": {"kind": "ege", "min_score": 140}, "quote": "x"}]},
            "requirement result.min_score: 140 is outside 0..100",
        ),
    ],
)
def test_implausible_values_fail(changes: dict[str, Any], problem: str) -> None:
    assert problem in checks.check_sanity(snap(parsed(**changes)), None, TODAY).problems


def test_deadline_that_jumped_about_a_year_fails_and_a_small_move_passes() -> None:
    published = snap(parsed())
    jumped = snap(parsed(deadline_on="2027-12-20", ends_on="2027-12-31"))
    assert checks.check_sanity(jumped, published, TODAY).problems == (
        "deadline_on moved by 339 days: looks like another year",
    )
    assert checks.check_sanity(snap(parsed(deadline_on="2027-01-25")), published, TODAY).passed


# Check 4: provenance ---------------------------------------------------------------------------


def test_record_needs_a_source_link_and_a_verification_time() -> None:
    good = snap(parsed())
    assert checks.check_provenance(good, source_url="https://courses.example/", verified_at=VERIFIED).passed
    assert checks.check_provenance(good, source_url=None, verified_at=VERIFIED).problems == ("the source has no link",)
    assert checks.check_provenance(
        {**good, "url": "courses"}, source_url="https://a.example", verified_at=VERIFIED
    ).problems == ("the record has no link",)
    assert not checks.check_provenance(good, source_url="https://a.example", verified_at=None).passed


def test_report_passes_only_when_all_four_pass_and_is_stored_with_reasons() -> None:
    ok = checks.CheckResult(passed=True)
    failed = checks.CheckResult(passed=False, problems=("title: not on the page",))
    assert checks.ChecksReport(ok, ok, ok, ok).passed
    report = checks.ChecksReport(failed, ok, ok, ok, dropped=("outcome: unknown type 'glory'",))
    assert not report.passed
    assert report.as_dict() == {
        "grounding": {"passed": False, "problems": ["title: not on the page"]},
        "agreement": {"passed": True, "problems": []},
        "sanity": {"passed": True, "problems": []},
        "provenance": {"passed": True, "problems": []},
        "passed": False,
        "dropped": ["outcome: unknown type 'glory'"],
    }


# Snapshots and differences ---------------------------------------------------------------------


def test_difference_lists_changed_fields_only() -> None:
    old, new = snap(parsed()), snap(parsed(deadline_on="2027-01-20", price=500))
    assert snapshot.diff(old, new) == {
        "deadline_on": {"old": "2027-01-15", "new": "2027-01-20"},
        "price": {"old": 0, "new": 500},
    }
    assert snapshot.diff(old, snap(parsed())) == {}


def test_only_moved_dates_count_as_a_moved_deadline() -> None:
    old = snap(parsed())
    assert snapshot.is_date_only(snapshot.diff(old, snap(parsed(deadline_on="2027-01-20"))))
    assert not snapshot.is_date_only(snapshot.diff(old, snap(parsed(deadline_on="2027-01-20", price=500))))
    assert not snapshot.is_date_only({})


def test_outcome_naming_an_unknown_program_is_left_out_and_reported() -> None:
    benefit = {
        "type": "exam_100",
        "condition": "prize_winner",
        "subject": "informatics",
        "program": {"organization": "ВШЭ", "name": "Программная инженерия"},
        "quote": "x",
    }
    item = parsed(outcomes=[benefit])
    built, unresolved = snapshot.build_snapshot(item, url="https://a.example", program_ids={}, next_ids={})
    assert built["outcomes"] == []
    assert unresolved == ["outcome: program 'ВШЭ' / 'Программная инженерия' is not in the catalog"]

    program_id = str(uuid.uuid4())
    ref = ProgramRef(organization="ВШЭ", name="Программная инженерия")
    built, unresolved = snapshot.build_snapshot(
        item, url="https://a.example", program_ids={ref: program_id}, next_ids={}
    )
    assert [o["program_id"] for o in built["outcomes"]] == [program_id]
    assert unresolved == []
    assert snapshot.affected_program_ids(snap(parsed()), built) == [program_id]


# Feed ------------------------------------------------------------------------------------------


def _opportunity(title: str, kind: OpportunityKind, deadline: date | None) -> Opportunity:
    return Opportunity(
        id=uuid.uuid4(),
        organization_id=uuid.uuid4(),
        organization_name="Организация",
        kind=kind,
        title=title,
        url=None,
        audience_track=None,
        grade_min=None,
        grade_max=None,
        format=None,
        price=None,
        hours_total=None,
        hours_per_week=None,
        starts_on=None,
        deadline_on=deadline,
        ends_on=None,
        status=OpportunityStatus.PUBLISHED,
        is_stale=False,
        verified_at=None,
        requirements=(),
        outcomes=(),
    )


def test_feed_mixes_kinds_and_puts_near_deadlines_first() -> None:
    pool = [
        _opportunity("Курс без срока", OpportunityKind.COURSE, None),
        _opportunity("Курс к марту", OpportunityKind.COURSE, date(2027, 3, 1)),
        _opportunity("Курс к январю", OpportunityKind.COURSE, date(2027, 1, 10)),
        _opportunity("Олимпиада", OpportunityKind.OLYMPIAD, date(2027, 2, 1)),
        _opportunity("Стажировка", OpportunityKind.INTERNSHIP, None),
    ]
    assert [o.title for o in arrange_feed(pool, limit=4)] == [
        "Курс к январю",
        "Стажировка",
        "Олимпиада",
        "Курс к марту",
    ]
    assert arrange_feed([], limit=5) == []
