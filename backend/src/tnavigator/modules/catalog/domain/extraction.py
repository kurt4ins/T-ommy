"""The unified format of an extracted record and the parsing of a model's answer into it.

A model answers with free JSON. Only what fits the closed lists of requirement and
outcome types survives: everything else is dropped and reported, never guessed.
"""

from dataclasses import dataclass, field
from datetime import date
from typing import Any

from tnavigator.modules.catalog.domain.values import (
    MAX_SKILL_LEVEL,
    MIN_SKILL_LEVEL,
    SKILL_VOCABULARY,
    AudienceTrack,
    OpportunityFormat,
    OpportunityKind,
    OutcomeCondition,
    OutcomeType,
    RequirementType,
    Subject,
)

INT_FIELDS = ("grade_min", "grade_max", "price", "hours_total", "hours_per_week")
DATE_FIELDS = ("starts_on", "deadline_on", "ends_on")
SCALAR_FIELDS = ("title", "kind", "url", "audience_track", "format", *INT_FIELDS, *DATE_FIELDS)

# Keys allowed inside ``value`` of a requirement, per type. Unknown keys are dropped.
_VALUE_KEYS: dict[RequirementType, dict[str, type]] = {
    RequirementType.GRADE: {"min": int, "max": int},
    RequirementType.REGION: {"regions": list},
    RequirementType.SKILL: {},
    RequirementType.RESULT: {"kind": str, "subject": str, "min_score": int, "description": str},
    RequirementType.TIME: {"hours_per_week": int, "hours_total": int},
    RequirementType.MONEY: {"amount": int, "period": str},
}


@dataclass(frozen=True, slots=True)
class ProgramRef:
    """How a page names a university program: resolved to a program of the catalog later."""

    organization: str
    name: str


@dataclass(frozen=True, slots=True)
class ExtractedRequirement:
    type: RequirementType
    skill_code: str | None = None
    min_level: int | None = None
    value: dict[str, Any] | None = None
    quote: str | None = None


@dataclass(frozen=True, slots=True)
class ExtractedOutcome:
    type: OutcomeType
    condition: OutcomeCondition | None = None
    confirm_min_score: int | None = None
    skill_code: str | None = None
    level: int | None = None
    program: ProgramRef | None = None
    subject: str | None = None
    points: int | None = None
    next_title: str | None = None
    quote: str | None = None


@dataclass(frozen=True, slots=True)
class ExtractedOpportunity:
    title: str
    kind: OpportunityKind
    url: str | None = None
    audience_track: str | None = None
    format: str | None = None
    grade_min: int | None = None
    grade_max: int | None = None
    price: int | None = None
    hours_total: int | None = None
    hours_per_week: int | None = None
    starts_on: date | None = None
    deadline_on: date | None = None
    ends_on: date | None = None
    requirements: tuple[ExtractedRequirement, ...] = ()
    outcomes: tuple[ExtractedOutcome, ...] = ()
    evidence: dict[str, str] = field(default_factory=dict)
    """Field name -> the sentence of the page the value was taken from."""
    dropped: tuple[str, ...] = ()
    """What the model returned but the unified format could not hold."""


def title_key(title: str) -> str:
    """Records of one source are told apart by title, ignoring case and spacing."""
    return " ".join(title.lower().replace("ё", "е").split())


def parse_extraction(raw: object) -> list[ExtractedOpportunity]:
    """Reads a model's answer. Raises ``ValueError`` when the answer has no usable shape at all."""
    if not isinstance(raw, dict) or not isinstance(raw.get("opportunities"), list):
        raise ValueError('expected an object with an "opportunities" list')
    items: list[ExtractedOpportunity] = []
    seen: set[str] = set()
    for entry in raw["opportunities"]:
        item = _parse_item(entry)
        if item is None or title_key(item.title) in seen:
            continue
        seen.add(title_key(item.title))
        items.append(item)
    return items


def _parse_item(entry: object) -> ExtractedOpportunity | None:
    if not isinstance(entry, dict):
        return None
    title = _text(entry.get("title"))
    kind = _enum(OpportunityKind, entry.get("kind"))
    if title is None or kind is None:
        return None
    dropped: list[str] = []
    scalars: dict[str, Any] = {
        "audience_track": _enum_field(AudienceTrack, entry, "audience_track", dropped),
        "format": _enum_field(OpportunityFormat, entry, "format", dropped),
    }
    for name in INT_FIELDS:
        scalars[name] = _int_field(entry, name, dropped)
    for name in DATE_FIELDS:
        scalars[name] = _date_field(entry, name, dropped)

    requirements = [_parse_requirement(r, dropped) for r in _list(entry.get("requirements"))]
    outcomes = [_parse_outcome(o, dropped) for o in _list(entry.get("outcomes"))]
    evidence_raw = entry.get("evidence")
    evidence = (
        {str(k): v.strip() for k, v in evidence_raw.items() if isinstance(v, str) and v.strip()}
        if isinstance(evidence_raw, dict)
        else {}
    )
    return ExtractedOpportunity(
        title=title,
        kind=kind,
        url=_text(entry.get("url")),
        requirements=tuple(r for r in requirements if r is not None),
        outcomes=tuple(o for o in outcomes if o is not None),
        evidence=evidence,
        dropped=tuple(dropped),
        **scalars,
    )


def _parse_requirement(entry: object, dropped: list[str]) -> ExtractedRequirement | None:
    if not isinstance(entry, dict):
        dropped.append("requirement: not an object")
        return None
    kind = _enum(RequirementType, entry.get("type"))
    if kind is None:
        dropped.append(f"requirement: unknown type {entry.get('type')!r}")
        return None
    quote = _text(entry.get("quote"))
    if kind is RequirementType.SKILL:
        code = _text(entry.get("skill_code"))
        level = _int(entry.get("min_level"))
        if code not in SKILL_VOCABULARY or level is None or not MIN_SKILL_LEVEL <= level <= MAX_SKILL_LEVEL:
            dropped.append(
                f"requirement: skill {code!r} with level {entry.get('min_level')!r} is not in the vocabulary"
            )
            return None
        return ExtractedRequirement(type=kind, skill_code=code, min_level=level, quote=quote)
    raw_value = entry.get("value")
    value: dict[str, Any] = {}
    if isinstance(raw_value, dict):
        for key, expected in _VALUE_KEYS[kind].items():
            item = raw_value.get(key)
            if expected is int:
                item = _int(item)
            elif expected is str:
                item = _text(item)
            elif expected is list:
                item = (
                    sorted({s.strip() for s in item if isinstance(s, str) and s.strip()})
                    if isinstance(item, list)
                    else None
                )
            if item not in (None, []):
                value[key] = item
    if not value:
        dropped.append(f"requirement: {kind.value} without a usable value")
        return None
    return ExtractedRequirement(type=kind, value=value, quote=quote)


def _parse_outcome(entry: object, dropped: list[str]) -> ExtractedOutcome | None:  # noqa: PLR0911 - one exit per rule
    if not isinstance(entry, dict):
        dropped.append("outcome: not an object")
        return None
    kind = _enum(OutcomeType, entry.get("type"))
    if kind is None:
        dropped.append(f"outcome: unknown type {entry.get('type')!r}")
        return None
    condition = _enum(OutcomeCondition, entry.get("condition"))
    if entry.get("condition") is not None and condition is None:
        dropped.append(f"outcome: unknown condition {entry.get('condition')!r}")
        return None
    subject = _enum(Subject, entry.get("subject"))
    if entry.get("subject") is not None and subject is None:
        dropped.append(f"outcome: unknown subject {entry.get('subject')!r}")
        return None
    skill_code = _text(entry.get("skill_code"))
    level = _int(entry.get("level"))
    points = _int(entry.get("points"))
    if kind is OutcomeType.SKILL and (
        skill_code not in SKILL_VOCABULARY or level is None or not MIN_SKILL_LEVEL <= level <= MAX_SKILL_LEVEL
    ):
        dropped.append(f"outcome: skill {skill_code!r} with level {entry.get('level')!r} is not in the vocabulary")
        return None
    if kind is OutcomeType.EXAM_100 and subject is None:
        dropped.append("outcome: exam_100 without a subject")
        return None
    if kind is OutcomeType.EXTRA_POINTS and points is None:
        dropped.append("outcome: extra_points without points")
        return None
    program_raw = entry.get("program")
    program = None
    if isinstance(program_raw, dict):
        organization, name = _text(program_raw.get("organization")), _text(program_raw.get("name"))
        if organization and name:
            program = ProgramRef(organization=organization, name=name)
    return ExtractedOutcome(
        type=kind,
        condition=condition,
        confirm_min_score=_int(entry.get("confirm_min_score")),
        skill_code=skill_code if kind is OutcomeType.SKILL else None,
        level=level if kind is OutcomeType.SKILL else None,
        program=program,
        subject=subject.value if subject else None,
        points=points if kind is OutcomeType.EXTRA_POINTS else None,
        next_title=_text(entry.get("next_title")) if kind is OutcomeType.NEXT_STAGE else None,
        quote=_text(entry.get("quote")),
    )


def _list(value: object) -> list[object]:
    return value if isinstance(value, list) else []


def _text(value: object) -> str | None:
    return value.strip() if isinstance(value, str) and value.strip() else None


def _int(value: object) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return None


def _enum[E](enum: type[E], value: object) -> E | None:
    try:
        return enum(value)  # type: ignore[call-arg]
    except ValueError:
        return None


def _enum_field(enum: type[Any], entry: dict[str, Any], name: str, dropped: list[str]) -> str | None:
    if entry.get(name) is None:
        return None
    member = _enum(enum, entry[name])
    if member is None:
        dropped.append(f"{name}: unknown value {entry[name]!r}")
        return None
    return str(member.value)


def _int_field(entry: dict[str, Any], name: str, dropped: list[str]) -> int | None:
    if entry.get(name) is None:
        return None
    number = _int(entry[name])
    if number is None:
        dropped.append(f"{name}: not a whole number {entry[name]!r}")
    return number


def _date_field(entry: dict[str, Any], name: str, dropped: list[str]) -> date | None:
    if entry.get(name) is None:
        return None
    try:
        return date.fromisoformat(str(entry[name]))
    except ValueError:
        dropped.append(f"{name}: not a date {entry[name]!r}")
        return None
