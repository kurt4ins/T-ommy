"""Reading an opportunity's requirements against a person.

The catalog stores requirements in one format; the type-specific part is a JSON ``value``:

- ``grade``: ``{"min": 9, "max": 11}`` (either bound may be absent)
- ``region``: ``{"regions": ["Москва", ...]}``
- ``skill``: the columns ``skill_code`` and ``min_level``
- ``result``: ``{"opportunity_id": "<uuid>", "condition": "prize_winner"}`` or ``{"subject": "math", "min_score": 75}``
- ``time``: ``{"hours_per_week": 6}``
- ``money``: ``{"amount": 5000}``

A requirement that cannot be read counts as not met: what did not parse does not get into plans.
"""

import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from typing import Any

from tnavigator.modules.planning.domain.admission import effective_scores
from tnavigator.modules.planning.domain.facts import (
    KINDS_WITH_TIMETABLE,
    REQUIREMENT_GRADE,
    REQUIREMENT_MONEY,
    REQUIREMENT_REGION,
    REQUIREMENT_RESULT,
    REQUIREMENT_SKILL,
    REQUIREMENT_TIME,
    RESULT_RANK,
    OpportunityFacts,
    Person,
    RequirementFacts,
)

_STRICT_FORMATS = frozenset({"online", "offline"})


@dataclass(frozen=True, slots=True)
class Unmet:
    """A requirement the person does not meet. ``type`` is the requirement type or ``track``/``format``."""

    type: str
    detail: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class ResultPrerequisite:
    """The person must first get this result in another opportunity."""

    opportunity_id: uuid.UUID
    condition: str | None


def _int(value: Mapping[str, Any], key: str) -> int | None:
    number = value.get(key)
    return number if isinstance(number, int) and not isinstance(number, bool) else None


def _unreadable(requirement: RequirementFacts) -> Unmet:
    return Unmet(requirement.type, {"problem": "unreadable"})


def _grade(requirement: RequirementFacts, person: Person) -> Unmet | None:
    value = requirement.value or {}
    low, high = _int(value, "min"), _int(value, "max")
    if low is None and high is None:
        return _unreadable(requirement)
    if (low is not None and person.grade < low) or (high is not None and person.grade > high):
        return Unmet(REQUIREMENT_GRADE, {"min": low, "max": high, "actual": person.grade})
    return None


def _region(requirement: RequirementFacts, person: Person) -> Unmet | None:
    regions = (requirement.value or {}).get("regions")
    if not isinstance(regions, list) or not all(isinstance(r, str) for r in regions):
        return _unreadable(requirement)
    if person.region.casefold() not in {r.casefold() for r in regions}:
        return Unmet(REQUIREMENT_REGION, {"regions": regions, "actual": person.region})
    return None


def _time(requirement: RequirementFacts, capacity: int) -> Unmet | None:
    hours = _int(requirement.value or {}, "hours_per_week")
    if hours is None:
        return _unreadable(requirement)
    return Unmet(REQUIREMENT_TIME, {"hours_per_week": hours, "actual": capacity}) if hours > capacity else None


def _money(requirement: RequirementFacts, person: Person) -> Unmet | None:
    amount = _int(requirement.value or {}, "amount")
    if amount is None:
        return _unreadable(requirement)
    return Unmet(REQUIREMENT_MONEY, {"amount": amount}) if amount > 0 and not person.paid_prep else None


def _score_result(requirement: RequirementFacts, person: Person) -> Unmet | None:
    value = requirement.value or {}
    subject, minimum = value.get("subject"), _int(value, "min_score")
    if not isinstance(subject, str) or minimum is None:
        return _unreadable(requirement)
    known = effective_scores(person.scores).get(subject)
    # A score the person does not have yet cannot be called insufficient.
    if known is not None and known.score < minimum:
        return Unmet(REQUIREMENT_RESULT, {"subject": subject, "min_score": minimum, "actual": known.score})
    return None


def _result_prerequisite(requirement: RequirementFacts) -> ResultPrerequisite | None:
    value = requirement.value or {}
    try:
        opportunity_id = uuid.UUID(str(value["opportunity_id"]))
    except (KeyError, ValueError):
        return None
    condition = value.get("condition")
    if condition is not None and condition not in RESULT_RANK:
        return None
    return ResultPrerequisite(opportunity_id, condition)


def _skill(requirement: RequirementFacts) -> Unmet | None:
    unreadable = requirement.skill_code is None or requirement.min_level is None
    return _unreadable(requirement) if unreadable else None


def _result(requirement: RequirementFacts, person: Person) -> Unmet | None:
    if "opportunity_id" in (requirement.value or {}):
        return None if _result_prerequisite(requirement) else _unreadable(requirement)
    return _score_result(requirement, person)


def _fixed(requirement: RequirementFacts, person: Person, capacity: int) -> Unmet | None:
    """The part of a requirement that depends only on the person, not on other steps."""
    checks: dict[str, Callable[[], Unmet | None]] = {
        REQUIREMENT_GRADE: lambda: _grade(requirement, person),
        REQUIREMENT_REGION: lambda: _region(requirement, person),
        REQUIREMENT_TIME: lambda: _time(requirement, capacity),
        REQUIREMENT_MONEY: lambda: _money(requirement, person),
        REQUIREMENT_SKILL: lambda: _skill(requirement),
        REQUIREMENT_RESULT: lambda: _result(requirement, person),
    }
    check = checks.get(requirement.type)
    return check() if check else _unreadable(requirement)


def unmet_personal(opportunity: OpportunityFacts, person: Person, *, capacity: int) -> list[Unmet]:
    """Requirements no other step can close: who the person is, their time and money."""
    unmet: list[Unmet] = []
    if opportunity.next_season:
        person = replace(person, grade=person.grade + 1)  # by then the person is a grade older
    if opportunity.audience_track is not None and opportunity.audience_track != person.track:
        unmet.append(Unmet("track", {"required": opportunity.audience_track, "actual": person.track}))
    low, high = opportunity.grade_min, opportunity.grade_max
    if (low is not None and person.grade < low) or (high is not None and person.grade > high):
        unmet.append(Unmet(REQUIREMENT_GRADE, {"min": low, "max": high, "actual": person.grade}))
    if person.format in _STRICT_FORMATS and opportunity.format in _STRICT_FORMATS - {person.format}:
        unmet.append(Unmet("format", {"required": opportunity.format, "actual": person.format}))
    if (opportunity.price or 0) > 0 and not person.paid_prep:
        unmet.append(Unmet(REQUIREMENT_MONEY, {"amount": opportunity.price}))
    if opportunity.has_timetable and (opportunity.hours_per_week or 0) > capacity:
        unmet.append(Unmet(REQUIREMENT_TIME, {"hours_per_week": opportunity.hours_per_week, "actual": capacity}))
    for requirement in opportunity.requirements:
        if requirement.type == REQUIREMENT_REGION and person.ready_to_relocate and movable(opportunity):
            continue
        problem = _fixed(requirement, person, capacity)
        if problem is not None:
            unmet.append(problem)
    return unmet


def movable(opportunity: OpportunityFacts) -> bool:
    """Whether moving to the region is enough: a course or an internship asks where one is during it.

    An olympiad or an exam limited to a region asks where one lives and studies, which moving for it does not change.
    """
    return opportunity.kind in KINDS_WITH_TIMETABLE


def skill_gaps(opportunity: OpportunityFacts, person: Person) -> list[RequirementFacts]:
    """Skills the opportunity needs above the person's level. An unknown skill counts as zero."""
    return [
        requirement
        for requirement in opportunity.requirements
        if requirement.type == REQUIREMENT_SKILL
        and requirement.skill_code is not None
        and requirement.min_level is not None
        and person.skill(requirement.skill_code) < requirement.min_level
    ]


def result_prerequisites(opportunity: OpportunityFacts, person: Person) -> list[ResultPrerequisite]:
    """Results in other opportunities the person still has to get."""
    missing: list[ResultPrerequisite] = []
    for requirement in opportunity.requirements:
        if requirement.type != REQUIREMENT_RESULT:
            continue
        needed = _result_prerequisite(requirement)
        if needed is None:
            continue
        have = person.best_result(needed.opportunity_id)
        enough = have is not None and RESULT_RANK.get(have, 0) >= RESULT_RANK.get(
            needed.condition or "participation", 0
        )
        if not enough:
            missing.append(needed)
    return missing
