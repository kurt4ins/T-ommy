"""An independent check of a plan, step by step.

The service has its own validator and never shows a plan that fails it, so "the validator agrees
with itself" measures nothing. This file re-derives, from the catalog and the profile alone, whether
a person can actually do each step: it exists, it is still open, it suits them, its requirements
are met by then, and the weeks are not overloaded. The same check is applied to plans a bare
model writes, which is what makes the two comparable.
"""

import uuid
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from enum import StrEnum
from typing import Any

OWN_PREPARATION_KIND = "exam_prep"
OPEN_STATUSES = frozenset({"planned", "in_progress"})
STRICT_FORMATS = frozenset({"online", "offline"})
_EPSILON = 1e-6


class Problem(StrEnum):
    UNKNOWN_OPPORTUNITY = "unknown_opportunity"
    NOT_PUBLISHED = "not_published"
    CLOSED = "closed"
    """The deadline or the last day of the opportunity is in the past."""
    AFTER_DEADLINE = "after_deadline"
    """The step is scheduled past the date it has to be done by."""
    BEFORE_START = "before_start"
    WRONG_TRACK = "wrong_track"
    WRONG_GRADE = "wrong_grade"
    WRONG_FORMAT = "wrong_format"
    NOT_FREE = "not_free"
    SKILL_MISSING = "skill_missing"
    STAGE_SKIPPED = "stage_skipped"
    UNREADABLE_REQUIREMENT = "unreadable_requirement"
    WEEK_OVERLOAD = "week_overload"
    BAD_SCHEDULE = "bad_schedule"


@dataclass(frozen=True, slots=True)
class SkillGrant:
    code: str
    level: int


@dataclass(frozen=True, slots=True)
class OpportunityFacts:
    """What the check needs to know about a catalog record."""

    id: uuid.UUID
    title: str
    kind: str
    published: bool = True
    audience_track: str | None = None
    grade_min: int | None = None
    grade_max: int | None = None
    format: str | None = None
    price: int | None = None
    starts_on: date | None = None
    deadline_on: date | None = None
    ends_on: date | None = None
    skill_requirements: tuple[SkillGrant, ...] = ()
    grade_requirement: tuple[int | None, int | None] | None = None
    unreadable_requirements: int = 0
    gives_skills: tuple[SkillGrant, ...] = ()
    next_stage_ids: tuple[uuid.UUID, ...] = ()

    @property
    def due_on(self) -> date | None:
        return self.deadline_on or self.ends_on


@dataclass(frozen=True, slots=True)
class PersonFacts:
    track: str
    grade: int
    hours_per_week: int
    paid_prep: bool
    format: str = "any"
    skills: Mapping[str, int] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class PlannedStep:
    """A step of a plan in the shape both the service and a bare model can give."""

    key: str
    title: str
    kind: str
    status: str
    opportunity_id: uuid.UUID | None
    week_start: date
    week_end: date
    hours_planned: float

    @property
    def is_open(self) -> bool:
        return self.status in OPEN_STATUSES

    @property
    def weeks(self) -> list[date]:
        count = max((self.week_end - self.week_start).days // 7 + 1, 1)
        return [self.week_start + timedelta(weeks=i) for i in range(count)]


@dataclass(frozen=True, slots=True)
class StepVerdict:
    key: str
    title: str
    problems: tuple[Problem, ...]
    named_gaps: tuple[str, ...] = ()
    """Skills the step needs that nothing provides, where the service itself names the gap to the person."""

    @property
    def feasible(self) -> bool:
        return not self.problems and not self.named_gaps

    @property
    def conditional(self) -> bool:
        """Nothing is wrong with the step except a gap the plan openly names: neither doable as is nor an error."""
        return not self.problems and bool(self.named_gaps)


def week_of(day: date) -> date:
    return day - timedelta(days=day.weekday())


def step_from_api(step: Mapping[str, Any]) -> PlannedStep:
    """A step as the planning API returns it."""
    opportunity_id = step.get("opportunity_id")
    return PlannedStep(
        key=str(step.get("id") or step.get("step_id") or opportunity_id or step["title"]),
        title=str(step["title"]),
        kind=str(step["kind"]),
        status=str(step["status"]),
        opportunity_id=uuid.UUID(str(opportunity_id)) if opportunity_id else None,
        week_start=date.fromisoformat(str(step["week_start"])),
        week_end=date.fromisoformat(str(step["week_end"])),
        hours_planned=float(step["hours_planned"]),
    )


def _audience(step_facts: OpportunityFacts, person: PersonFacts) -> list[Problem]:
    problems: list[Problem] = []
    if step_facts.audience_track not in (None, "any", person.track):
        problems.append(Problem.WRONG_TRACK)
    bounds = [(step_facts.grade_min, step_facts.grade_max)]
    if step_facts.grade_requirement is not None:
        bounds.append(step_facts.grade_requirement)
    if any(
        (low is not None and person.grade < low) or (high is not None and person.grade > high) for low, high in bounds
    ):
        problems.append(Problem.WRONG_GRADE)
    if person.format in STRICT_FORMATS and step_facts.format in STRICT_FORMATS - {person.format}:
        problems.append(Problem.WRONG_FORMAT)
    if (step_facts.price or 0) > 0 and not person.paid_prep:
        problems.append(Problem.NOT_FREE)
    return problems


def _dates(step: PlannedStep, facts: OpportunityFacts, today: date) -> list[Problem]:
    problems: list[Problem] = []
    if step.week_end < step.week_start:
        problems.append(Problem.BAD_SCHEDULE)
    # Registration that has closed does not stop somebody who is already in.
    registration_closed = step.status == "planned" and facts.deadline_on is not None and facts.deadline_on < today
    if registration_closed or (facts.ends_on is not None and facts.ends_on < today):
        problems.append(Problem.CLOSED)
    has_timetable = facts.starts_on is not None and facts.ends_on is not None
    last_day = facts.ends_on if has_timetable else facts.due_on
    if last_day is not None and step.week_end > week_of(last_day):
        problems.append(Problem.AFTER_DEADLINE)
    if has_timetable and facts.starts_on is not None and step.week_start < week_of(facts.starts_on):
        problems.append(Problem.BEFORE_START)
    return problems


def _step_problems(
    step: PlannedStep, facts: OpportunityFacts | None, person: PersonFacts, today: date
) -> list[Problem]:
    """What is wrong with the step on its own, whatever else is in the plan."""
    if facts is None:
        if step.kind != OWN_PREPARATION_KIND or step.opportunity_id is not None:
            return [Problem.UNKNOWN_OPPORTUNITY]
        return [Problem.BAD_SCHEDULE] if step.week_end < step.week_start else []
    problems: list[Problem] = []
    if not facts.published:
        problems.append(Problem.NOT_PUBLISHED)
    problems += _dates(step, facts, today)
    problems += _audience(facts, person)
    if facts.unreadable_requirements:
        problems.append(Problem.UNREADABLE_REQUIREMENT)
    return problems


def check_plan(
    steps: Sequence[PlannedStep],
    *,
    opportunities: Mapping[uuid.UUID, OpportunityFacts],
    person: PersonFacts,
    today: date,
    named_gaps: Mapping[str, int] | None = None,
) -> list[StepVerdict]:
    """A verdict for every open step of the plan. Finished steps are history and are not judged.

    ``named_gaps`` are the skills the plan itself says it cannot cover (code to level): a step that
    lacks only such a skill is conditional, not infeasible. A gap the plan keeps silent about is a problem.
    """
    told = named_gaps or {}
    alive = [s for s in steps if s.status not in ("failed", "skipped", "not_needed")]
    facts_of = {s.key: opportunities.get(s.opportunity_id) if s.opportunity_id else None for s in steps}
    earlier_stages: dict[uuid.UUID, set[uuid.UUID]] = defaultdict(set)
    for stage in opportunities.values():
        for next_id in stage.next_stage_ids:
            earlier_stages[next_id].add(stage.id)

    loads: dict[date, float] = defaultdict(float)
    for step in steps:
        if step.is_open and step.week_end >= step.week_start:
            for week in step.weeks:
                loads[week] += step.hours_planned / len(step.weeks)
    overloaded = {week for week, hours in loads.items() if hours > person.hours_per_week + _EPSILON}

    def provided_before(step: PlannedStep, code: str, level: int) -> bool:
        for other in alive:
            given = facts_of.get(other.key)
            if other.key == step.key or given is None:
                continue
            in_time = other.status == "done" or other.week_end <= step.week_end
            if in_time and any(g.code == code and g.level >= level for g in given.gives_skills):
                return True
        return False

    def stage_reached(step: PlannedStep, facts: OpportunityFacts) -> bool:
        gates = earlier_stages.get(facts.id)
        if not gates:
            return True
        return any(
            other.opportunity_id in gates and (other.status == "done" or other.week_end <= step.week_end)
            for other in alive
            if other.key != step.key
        )

    verdicts: list[StepVerdict] = []
    for step in steps:
        if not step.is_open:
            continue
        problems = _step_problems(step, facts_of[step.key], person, today)
        gaps: tuple[str, ...] = ()
        known = facts_of[step.key]
        if known is not None:
            missing = [
                need
                for need in known.skill_requirements
                if person.skills.get(need.code, 0) < need.level and not provided_before(step, need.code, need.level)
            ]
            gaps = tuple(sorted(need.code for need in missing if told.get(need.code, 0) >= need.level))
            if len(gaps) < len(missing):
                problems.append(Problem.SKILL_MISSING)
            if not stage_reached(step, known):
                problems.append(Problem.STAGE_SKIPPED)
        if any(week in overloaded for week in step.weeks) and step.hours_planned > 0:
            problems.append(Problem.WEEK_OVERLOAD)
        verdicts.append(StepVerdict(step.key, step.title, tuple(dict.fromkeys(problems)), gaps))
    return verdicts


def feasible_share(verdicts: Sequence[StepVerdict]) -> float | None:
    """Share of steps a person can actually do. ``None`` for a plan with no open steps."""
    return sum(v.feasible for v in verdicts) / len(verdicts) if verdicts else None


def named_skill_gaps(metrics: Mapping[str, Any] | None) -> dict[str, int]:
    """The skill gaps a version names in ``metrics["uncovered"]``: code to the highest level it lacks."""
    gaps: dict[str, int] = {}
    for need in (metrics or {}).get("uncovered", []):
        if need.get("kind") == "skill" and need.get("subject"):
            gaps[str(need["subject"])] = max(gaps.get(str(need["subject"]), 0), int(need.get("level") or 0))
    return gaps
