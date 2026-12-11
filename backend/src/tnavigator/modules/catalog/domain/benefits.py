"""Benefits a university grants to olympiad diploma holders, read from the university's own document.

Such a document links an olympiad (and its profile) to a program: this is what makes one olympiad
a step shared by several variants of a goal. A row is trusted only when the document says it literally.
"""

from dataclasses import dataclass
from typing import Any

from tnavigator.modules.catalog.domain.checks import MAX_EXAM_SCORE, CheckResult, numbers_in
from tnavigator.modules.catalog.domain.extraction import title_key
from tnavigator.modules.catalog.domain.pagetext import normalize
from tnavigator.modules.catalog.domain.values import OutcomeCondition, OutcomeType, Subject

BENEFIT_TYPES = (OutcomeType.ADMISSION_WITHOUT_EXAMS, OutcomeType.EXAM_100)


@dataclass(frozen=True, slots=True)
class ExtractedBenefit:
    olympiad: str
    profile: str
    program: str
    type: OutcomeType
    condition: OutcomeCondition
    subject: str | None
    confirm_min_score: int | None
    quote: str | None

    @property
    def key(self) -> tuple[str, ...]:
        """What makes two rows the same benefit."""
        return (
            title_key(self.olympiad),
            title_key(self.profile),
            title_key(self.program),
            self.type.value,
            self.condition.value,
            self.subject or "",
        )

    @property
    def label(self) -> str:
        return f"{self.olympiad} ({self.profile}) -> {self.program}: {self.type.value}"


def parse_benefits(raw: object) -> tuple[list[ExtractedBenefit], list[str]]:
    """Reads a model's answer. Returns usable rows and what was dropped. ``ValueError`` on a shapeless answer."""
    if not isinstance(raw, dict) or not isinstance(raw.get("benefits"), list):
        raise ValueError('expected an object with a "benefits" list')
    rows: dict[tuple[str, ...], ExtractedBenefit] = {}
    dropped: list[str] = []
    for entry in raw["benefits"]:
        row = _parse_row(entry)
        if isinstance(row, str):
            dropped.append(row)
        else:
            rows.setdefault(row.key, row)
    return list(rows.values()), dropped


def _parse_row(entry: Any) -> ExtractedBenefit | str:  # noqa: PLR0911 - one exit per rule
    if not isinstance(entry, dict):
        return "benefit: not an object"
    names = [entry.get(name) for name in ("olympiad", "profile", "program")]
    if not all(isinstance(name, str) and name.strip() for name in names):
        return "benefit: olympiad, profile and program are all required"
    olympiad, profile, program = (str(name).strip() for name in names)
    label = f"benefit {olympiad!r} / {program!r}"
    try:
        kind = OutcomeType(str(entry.get("type")))
        condition = OutcomeCondition(str(entry.get("condition")))
        subject = Subject(entry["subject"]).value if entry.get("subject") is not None else None
    except ValueError:
        return f"{label}: type, condition or subject is outside the closed lists"
    if kind not in BENEFIT_TYPES or condition is OutcomeCondition.PARTICIPATION:
        return f"{label}: not a benefit for a winner or a prize winner"
    if kind is OutcomeType.EXAM_100 and subject is None:
        return f"{label}: exam_100 without a subject"
    score = entry.get("confirm_min_score")
    if score is not None and (isinstance(score, bool) or not isinstance(score, int)):
        return f"{label}: confirm_min_score is not a whole number"
    quote = entry.get("quote")
    return ExtractedBenefit(
        olympiad=olympiad,
        profile=profile,
        program=program,
        type=kind,
        condition=condition,
        subject=subject if kind is OutcomeType.EXAM_100 else None,
        confirm_min_score=score,
        quote=quote.strip() if isinstance(quote, str) and quote.strip() else None,
    )


def check_benefit_grounding(row: ExtractedBenefit, page_text: str) -> CheckResult:
    """The row is one literal fragment of the document that names the olympiad, the profile and the program."""
    if not row.quote:
        return CheckResult(passed=False, problems=(f"{row.label}: no quote from the page",))
    quote = normalize(row.quote)
    if quote not in normalize(page_text):
        return CheckResult(passed=False, problems=(f"{row.label}: the quote is not on the page",))
    problems = [
        f"{row.label}: {name} {value!r} is not in the quote"
        for name, value in (("olympiad", row.olympiad), ("profile", row.profile), ("program", row.program))
        if normalize(value) not in quote
    ]
    numbers = [n for n in (row.confirm_min_score,) if n is not None]
    if row.type is OutcomeType.EXAM_100:
        numbers.append(MAX_EXAM_SCORE)
    missing = [n for n in numbers if n not in numbers_in(row.quote)]
    if missing:
        problems.append(f"{row.label}: {missing} not in the quote")
    return CheckResult(passed=not problems, problems=tuple(problems))


def check_benefit_agreement(row: ExtractedBenefit, other: ExtractedBenefit | None) -> CheckResult:
    if other is None:
        return CheckResult(passed=False, problems=(f"{row.label}: the other run did not find this row",))
    if row.confirm_min_score != other.confirm_min_score:
        problem = (
            f"{row.label}: runs disagree on confirm_min_score ({row.confirm_min_score} vs {other.confirm_min_score})"
        )
        return CheckResult(passed=False, problems=(problem,))
    return CheckResult(passed=True)


def matches_olympiad(row: ExtractedBenefit, opportunity_title: str) -> bool:
    """A catalog record is the olympiad a row speaks about when its title names both the olympiad and the profile."""
    title = title_key(opportunity_title)
    return title_key(row.olympiad) in title and title_key(row.profile) in title


def as_outcome(row: ExtractedBenefit, program_id: str) -> dict[str, Any]:
    return {
        "type": row.type.value,
        "condition": row.condition.value,
        "confirm_min_score": row.confirm_min_score,
        "skill_code": None,
        "level": None,
        "program_id": program_id,
        "subject": row.subject,
        "points": None,
        "next_opportunity_id": None,
    }
