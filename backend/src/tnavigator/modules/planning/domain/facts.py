"""Facts the planning rules work with: what the catalog and the profile know, as plain values.

The domain layer cannot import other modules, so the application layer copies the
catalog and profile objects into these types. String fields hold the same codes
as the owning module's enumerations (``"budget"``, ``"ege"``, ``"exam_100"`` and so on).
"""

import uuid
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from typing import Any

FUNDING_BUDGET = "budget"
FUNDING_PAID = "paid"

EXAM_EGE = "ege"
EXAM_INTERNAL = "internal"

OUTCOME_ADMISSION_WITHOUT_EXAMS = "admission_without_exams"
OUTCOME_EXAM_100 = "exam_100"
OUTCOME_EXTRA_POINTS = "extra_points"
OUTCOME_SKILL = "skill"
OUTCOME_NEXT_STAGE = "next_stage"
BENEFIT_OUTCOMES = frozenset({OUTCOME_ADMISSION_WITHOUT_EXAMS, OUTCOME_EXAM_100, OUTCOME_EXTRA_POINTS})

REQUIREMENT_GRADE = "grade"
REQUIREMENT_REGION = "region"
REQUIREMENT_SKILL = "skill"
REQUIREMENT_RESULT = "result"
REQUIREMENT_TIME = "time"
REQUIREMENT_MONEY = "money"

KIND_INTERNSHIP = "internship"
KINDS_WITH_TIMETABLE = frozenset({"course", "internship", "event"})
"""These run on their own dates; an olympiad or an exam is prepared for before its date."""

STATUS_PUBLISHED = "published"

# How strong a result is. An outcome with a condition is earned by a result of the same rank or higher.
RESULT_RANK: Mapping[str, int] = {
    "participation": 0,
    "participant": 0,
    "score": 0,
    "prize_winner": 1,
    "winner": 2,
}

INTERNAL_SCORE_PREFIX = "internal:"


def score_key(exam_kind: str, subject: str) -> str:
    """The subject under which a person's score for this exam is stored.

    The profile keeps one ``subject`` string per score. A university's own test
    is stored as ``internal:<subject>`` so that it never mixes with the EGE score.
    """
    return subject if exam_kind == EXAM_EGE else f"{INTERNAL_SCORE_PREFIX}{subject}"


def week_of(day: date) -> date:
    """Monday of the week the day belongs to. Planning goes by weeks."""
    return day - timedelta(days=day.weekday())


@dataclass(frozen=True, slots=True)
class ExamRule:
    year: int
    subject: str
    exam_kind: str
    min_score: int | None
    choice_group: int | None


@dataclass(frozen=True, slots=True)
class PassingScore:
    year: int
    funding: str
    passing_score: int | None


@dataclass(frozen=True, slots=True)
class ProgramFacts:
    id: uuid.UUID
    organization_id: uuid.UUID
    name: str
    max_total_score: int | None
    exam_rules: tuple[ExamRule, ...] = ()
    passing_scores: tuple[PassingScore, ...] = ()

    def current_rules(self) -> tuple[int | None, tuple[ExamRule, ...]]:
        """Exam rules of the latest known year."""
        if not self.exam_rules:
            return None, ()
        year = max(rule.year for rule in self.exam_rules)
        return year, tuple(rule for rule in self.exam_rules if rule.year == year)


@dataclass(frozen=True, slots=True)
class RequirementFacts:
    type: str
    skill_code: str | None = None
    min_level: int | None = None
    value: Mapping[str, Any] | None = None


@dataclass(frozen=True, slots=True)
class OutcomeFacts:
    id: uuid.UUID
    type: str
    condition: str | None = None
    confirm_min_score: int | None = None
    skill_code: str | None = None
    level: int | None = None
    program_id: uuid.UUID | None = None
    subject: str | None = None
    points: int | None = None
    next_opportunity_id: uuid.UUID | None = None

    def earned_by(self, result: str | None) -> bool:
        """Whether a result of this rank fulfils the outcome's condition."""
        needed = RESULT_RANK.get(self.condition or "participation", 0)
        return RESULT_RANK.get(result or "participant", 0) >= needed

    def given_on_completion(self) -> bool:
        """Whether simply finishing the step is enough, without winning anything."""
        return RESULT_RANK.get(self.condition or "participation", 0) == 0


@dataclass(frozen=True, slots=True)
class OpportunityFacts:
    id: uuid.UUID
    organization_id: uuid.UUID
    kind: str
    title: str
    status: str = STATUS_PUBLISHED
    is_stale: bool = False
    audience_track: str | None = None
    grade_min: int | None = None
    grade_max: int | None = None
    format: str | None = None
    price: int | None = None
    hours_total: int | None = None
    hours_per_week: int | None = None
    starts_on: date | None = None
    deadline_on: date | None = None
    ends_on: date | None = None
    requirements: tuple[RequirementFacts, ...] = ()
    outcomes: tuple[OutcomeFacts, ...] = ()
    next_season: bool = False
    """The dates are last season's plus a year: this season is missed, the next one is not announced yet."""

    @property
    def has_timetable(self) -> bool:
        return self.kind in KINDS_WITH_TIMETABLE and self.starts_on is not None and self.ends_on is not None

    @property
    def due_on(self) -> date | None:
        """The date the person must not miss: what reminders are sent about."""
        return self.deadline_on or self.ends_on

    @property
    def work_end(self) -> date | None:
        """The last day work on the step can be planned for.

        An olympiad is prepared for until it is over, not until its registration closes: the
        registration date is what the person must not miss (``due_on``), not the end of the work.
        """
        return self.ends_on or self.deadline_on

    def planned_hours(self) -> int | None:
        """Total effort, or ``None`` when the catalog does not know it."""
        if self.hours_total is not None:
            return self.hours_total
        if self.hours_per_week is not None and self.starts_on is not None and self.ends_on is not None:
            weeks = (week_of(self.ends_on) - week_of(self.starts_on)).days // 7 + 1
            return self.hours_per_week * weeks
        return None


@dataclass(frozen=True, slots=True)
class Score:
    """One stored exam score. ``kind`` is ``trial``, ``predicted`` or ``final``."""

    subject: str
    score: int
    kind: str
    taken_on: date | None = None


@dataclass(frozen=True, slots=True)
class AchievementFact:
    """The person took part in an opportunity with this result."""

    opportunity_id: uuid.UUID
    result: str


@dataclass(frozen=True, slots=True)
class Person:
    """Snapshot of the profile at the moment of planning."""

    track: str
    grade: int
    region: str
    hours_per_week: int
    paid_prep: bool = False
    paid_tuition: bool = False
    prep_budget_monthly: int | None = None
    format: str = "any"
    ready_to_relocate: bool = False
    """Ready to study or work in another city: a requirement of where one lives does not stop them."""
    skill_levels: Mapping[str, int] = field(default_factory=dict)
    scores: tuple[Score, ...] = ()
    achievements: tuple[AchievementFact, ...] = ()

    def skill(self, code: str) -> int:
        """An unknown skill counts as zero."""
        return self.skill_levels.get(code, 0)

    def best_result(self, opportunity_id: uuid.UUID) -> str | None:
        results = [a.result for a in self.achievements if a.opportunity_id == opportunity_id]
        return max(results, key=lambda r: RESULT_RANK.get(r, 0)) if results else None


def earned_outcomes(person: Person, opportunities: Mapping[uuid.UUID, OpportunityFacts]) -> tuple[OutcomeFacts, ...]:
    """Outcomes the person has already earned with their achievements."""
    earned: dict[uuid.UUID, OutcomeFacts] = {}
    for achievement in person.achievements:
        opportunity = opportunities.get(achievement.opportunity_id)
        if opportunity is None:
            continue
        for outcome in opportunity.outcomes:
            if outcome.earned_by(achievement.result):
                earned[outcome.id] = outcome
    return tuple(earned.values())


def with_finished_steps(
    person: Person, finished: tuple[AchievementFact, ...], opportunities: Mapping[uuid.UUID, OpportunityFacts]
) -> Person:
    """The person with the plan's finished steps counted in, even before the profile has recorded them."""
    with_steps = replace(person, achievements=person.achievements + finished)
    levels = dict(person.skill_levels)
    for outcome in earned_outcomes(with_steps, opportunities):
        if outcome.type == OUTCOME_SKILL and outcome.skill_code is not None:
            levels[outcome.skill_code] = max(levels.get(outcome.skill_code, 0), outcome.level or 0)
    return replace(with_steps, skill_levels=levels)
