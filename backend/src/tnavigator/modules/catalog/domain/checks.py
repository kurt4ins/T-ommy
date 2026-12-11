"""The four automatic checks an extracted record passes before it is published.

1. Grounding: every extracted value is literally on the page.
2. Agreement: two independent extraction runs gave the same record.
3. Sanity: dates within the current academic cycle, no deadline jumping a year, numbers within limits.
4. Provenance: the record carries a link to its source and the time it was verified.
"""

import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any

from tnavigator.modules.catalog.domain.extraction import DATE_FIELDS, INT_FIELDS, ExtractedOpportunity
from tnavigator.modules.catalog.domain.pagetext import normalize
from tnavigator.modules.catalog.domain.snapshot import Snapshot, comparable
from tnavigator.modules.catalog.domain.values import MAX_SKILL_LEVEL, MIN_SKILL_LEVEL, OutcomeType

CHECK_NAMES = ("grounding", "agreement", "sanity", "provenance")

_MONTHS = {
    "январ": 1,
    "феврал": 2,
    "март": 3,
    "апрел": 4,
    "мая": 5,
    "май": 5,
    "мае": 5,
    "июн": 6,
    "июл": 7,
    "август": 8,
    "сентябр": 9,
    "октябр": 10,
    "ноябр": 11,
    "декабр": 12,
}
_WORD_DATE = re.compile(r"(?<!\d)(\d{1,2})(?:\s*-\s*(\d{1,2}))?\s+(" + "|".join(_MONTHS) + r")[а-я]*(?:\s+(\d{4}))?")
_NUMERIC_DATE = re.compile(r"(?<!\d)(\d{1,2})\.(\d{1,2})(?:\.(\d{4}|\d{2}))?(?!\d)")
_ISO_DATE = re.compile(r"(?<!\d)(\d{4})-(\d{2})-(\d{2})(?!\d)")
_THOUSANDS = re.compile(r"(?<=\d)[\s  ](?=\d{3}(?!\d))")
_NUMBER = re.compile(r"\d+")
_FREE_WORDS = ("бесплатн", "без оплаты", "не взимается")

MAX_GRADE = 11
MAX_PRICE = 5_000_000
MAX_HOURS_PER_WEEK = 60
MAX_HOURS_TOTAL = 5_000
MAX_EXAM_SCORE = 100
MAX_EXTRA_POINTS = 10
DEADLINE_JUMP_DAYS = 300
ACADEMIC_YEAR_START_MONTH = 9


@dataclass(frozen=True, slots=True)
class CheckResult:
    passed: bool
    problems: tuple[str, ...] = ()

    def as_dict(self) -> dict[str, Any]:
        return {"passed": self.passed, "problems": list(self.problems)}


@dataclass(frozen=True, slots=True)
class ChecksReport:
    grounding: CheckResult
    agreement: CheckResult
    sanity: CheckResult
    provenance: CheckResult
    dropped: tuple[str, ...] = field(default=())

    @property
    def passed(self) -> bool:
        return all(getattr(self, name).passed for name in CHECK_NAMES)

    def as_dict(self) -> dict[str, Any]:
        """The form stored in ``opportunity_versions.checks``."""
        return {
            **{name: getattr(self, name).as_dict() for name in CHECK_NAMES},
            "passed": self.passed,
            "dropped": list(self.dropped),
        }


def _result(problems: list[str]) -> CheckResult:
    return CheckResult(passed=not problems, problems=tuple(problems))


# 1. Grounding ---------------------------------------------------------------------------------


def numbers_in(text: str) -> set[int]:
    """Whole numbers written in a text; "649 000" is read as 649000."""
    return {int(n) for n in _NUMBER.findall(_THOUSANDS.sub("", text))}


def date_in_text(value: date, text: str) -> bool:
    """Is this date written in the text: "15 января 2027", "5 - 15 февраля", "15.01.2027", "2027-01-15"."""
    text = normalize(text)
    for first, second, month, year in _WORD_DATE.findall(text):
        if _MONTHS[month] != value.month or (year and int(year) != value.year):
            continue
        if value.day in {int(first), int(second or first)}:
            return True
    for day, month, year in _NUMERIC_DATE.findall(text):
        if (int(day), int(month)) != (value.day, value.month):
            continue
        if not year or int(year) in {value.year, value.year % 100}:
            return True
    return any((int(y), int(m), int(d)) == (value.year, value.month, value.day) for y, m, d in _ISO_DATE.findall(text))


def _quote_problem(label: str, quote: str | None, page: str) -> str | None:
    if not quote:
        return f"{label}: no quote from the page"
    if normalize(quote) not in page:
        return f"{label}: the quote is not on the page"
    return None


def _numbers_problem(label: str, numbers: list[int], quote: str) -> str | None:
    missing = [n for n in numbers if n not in numbers_in(quote)]
    return f"{label}: {missing} not in the quote" if missing else None


def check_grounding(item: ExtractedOpportunity, page_text: str) -> CheckResult:  # noqa: PLR0912
    """Every value is literally on the page: the title itself, and each number and date inside a quote of the page."""
    page = normalize(page_text)
    problems: list[str] = []
    if normalize(item.title) not in page:
        problems.append("title: not on the page")

    for name in (*INT_FIELDS, *DATE_FIELDS):
        value = getattr(item, name)
        if value is None:
            continue
        quote = item.evidence.get(name)
        problem = _quote_problem(name, quote, page)
        if problem is None and quote is not None:
            if isinstance(value, date):
                problem = None if date_in_text(value, quote) else f"{name}: {value.isoformat()} not in the quote"
            elif name == "price" and value == 0 and any(word in normalize(quote) for word in _FREE_WORDS):
                problem = None
            else:
                problem = _numbers_problem(name, [value], quote)
        if problem:
            problems.append(problem)

    for index, requirement in enumerate(item.requirements):
        label = f"requirement {index + 1} ({requirement.type.value})"
        problem = _quote_problem(label, requirement.quote, page)
        if problem is None and requirement.quote is not None:
            numbers = [v for v in (requirement.value or {}).values() if isinstance(v, int)]
            problem = _numbers_problem(label, numbers, requirement.quote)
        if problem:
            problems.append(problem)

    for index, outcome in enumerate(item.outcomes):
        label = f"outcome {index + 1} ({outcome.type.value})"
        problem = _quote_problem(label, outcome.quote, page)
        if problem is None and outcome.quote is not None:
            numbers = [n for n in (outcome.confirm_min_score, outcome.points) if n is not None]
            if outcome.type is OutcomeType.EXAM_100:
                numbers.append(MAX_EXAM_SCORE)
            problem = _numbers_problem(label, numbers, outcome.quote)
        if problem:
            problems.append(problem)
    return _result(problems)


# 2. Agreement ---------------------------------------------------------------------------------


def check_agreement(first: ExtractedOpportunity, second: ExtractedOpportunity | None) -> CheckResult:
    """Two independent runs must give the same record."""
    if second is None:
        return _result(["the second run did not find this record"])
    a, b = comparable(first), comparable(second)
    return _result([f"{name}: runs disagree ({a[name]!r} vs {b[name]!r})" for name in a if a[name] != b[name]])


# 3. Sanity ------------------------------------------------------------------------------------


def academic_cycle_window(today: date) -> tuple[date, date]:
    """Dates a record of the current academic cycle may carry.

    The cycle runs from September to August. Announcements appear in the summer before it
    and reach into the autumn after it, so the window is 1 June .. 31 December of the next year.
    """
    start_year = today.year if today.month >= ACADEMIC_YEAR_START_MONTH else today.year - 1
    return date(start_year, 6, 1), date(start_year + 1, 12, 31)


def _range_problem(name: str, value: Any, low: int, high: int) -> str | None:
    if isinstance(value, int) and not low <= value <= high:
        return f"{name}: {value} is outside {low}..{high}"
    return None


def check_sanity(snapshot: Snapshot, previous: Snapshot | None, today: date) -> CheckResult:  # noqa: PLR0912
    problems: list[str] = []
    earliest, latest = academic_cycle_window(today)
    dates: dict[str, date] = {}
    for name in DATE_FIELDS:
        if snapshot.get(name):
            dates[name] = date.fromisoformat(snapshot[name])
            if not earliest <= dates[name] <= latest:
                problems.append(f"{name}: {snapshot[name]} is outside the current academic cycle")
    if "starts_on" in dates and "ends_on" in dates and dates["starts_on"] > dates["ends_on"]:
        problems.append("starts_on is later than ends_on")
    if "deadline_on" in dates and "ends_on" in dates and dates["deadline_on"] > dates["ends_on"]:
        problems.append("deadline_on is later than ends_on")
    if previous and previous.get("deadline_on") and "deadline_on" in dates:
        moved = abs(dates["deadline_on"] - date.fromisoformat(previous["deadline_on"]))
        if moved >= timedelta(days=DEADLINE_JUMP_DAYS):
            problems.append(f"deadline_on moved by {moved.days} days: looks like another year")

    limits = {
        "grade_min": (1, MAX_GRADE),
        "grade_max": (1, MAX_GRADE),
        "price": (0, MAX_PRICE),
        "hours_per_week": (1, MAX_HOURS_PER_WEEK),
        "hours_total": (1, MAX_HOURS_TOTAL),
    }
    for name, (low, high) in limits.items():
        if problem := _range_problem(name, snapshot.get(name), low, high):
            problems.append(problem)
    grade_min, grade_max = snapshot.get("grade_min"), snapshot.get("grade_max")
    if grade_min is not None and grade_max is not None and grade_min > grade_max:
        problems.append("grade_min is greater than grade_max")

    for requirement in snapshot.get("requirements", []):
        value = requirement.get("value") or {}
        for key, (low, high) in {
            "min": (1, MAX_GRADE),
            "max": (1, MAX_GRADE),
            "min_score": (0, MAX_EXAM_SCORE),
            "hours_per_week": (1, MAX_HOURS_PER_WEEK),
            "hours_total": (1, MAX_HOURS_TOTAL),
            "amount": (0, MAX_PRICE),
        }.items():
            if problem := _range_problem(f"requirement {requirement.get('type')}.{key}", value.get(key), low, high):
                problems.append(problem)
        if problem := _range_problem(
            "requirement min_level", requirement.get("min_level"), MIN_SKILL_LEVEL, MAX_SKILL_LEVEL
        ):
            problems.append(problem)
    for outcome in snapshot.get("outcomes", []):
        for key, (low, high) in {
            "confirm_min_score": (0, MAX_EXAM_SCORE),
            "points": (1, MAX_EXTRA_POINTS),
            "level": (MIN_SKILL_LEVEL, MAX_SKILL_LEVEL),
        }.items():
            if problem := _range_problem(f"outcome {outcome.get('type')}.{key}", outcome.get(key), low, high):
                problems.append(problem)
    return _result(problems)


# 4. Provenance --------------------------------------------------------------------------------


def _is_link(url: object) -> bool:
    return isinstance(url, str) and url.startswith(("https://", "http://")) and len(url) > len("https://")


def check_provenance(snapshot: Snapshot, *, source_url: str | None, verified_at: datetime | None) -> CheckResult:
    """A record is shown only with a link to where it came from and the time it was checked."""
    problems: list[str] = []
    if not _is_link(source_url):
        problems.append("the source has no link")
    if not _is_link(snapshot.get("url")):
        problems.append("the record has no link")
    if verified_at is None or verified_at.tzinfo is None:
        problems.append("no verification time")
    return _result(problems)


def source_excerpt(item: ExtractedOpportunity) -> str:
    """The sentences of the page the record rests on, for the person reviewing a quarantined record."""
    quotes = [*item.evidence.values(), *(r.quote for r in item.requirements), *(o.quote for o in item.outcomes)]
    unique = list(dict.fromkeys(q for q in quotes if q))
    return "\n".join(unique)
