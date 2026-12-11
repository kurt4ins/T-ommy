"""Admission calculation: the person's total for a program against last year's passing score.

Plain code, no model and no probabilities. The rules are the program's own:

1. Exams are mandatory or belong to a "choice" group; one subject of a group is taken.
2. A university's own test is a separate exam with its own minimum.
3. A subject minimum is checked apart from the total, and reported as a separate reason.
4. The total is compared with the passing score of the same program only.
5. A missing score or an unknown minimum makes the result "unknown": no total, no gap.
6. An olympiad benefit replaces the subject score with 100 and holds only under its conditions.
7. Every number carries its year.
8. Budget and paid places are compared separately.
"""

import uuid
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date
from enum import StrEnum

from tnavigator.errors import InvalidInputError
from tnavigator.modules.planning.domain.facts import (
    EXAM_EGE,
    OUTCOME_ADMISSION_WITHOUT_EXAMS,
    OUTCOME_EXAM_100,
    OUTCOME_EXTRA_POINTS,
    ExamRule,
    OutcomeFacts,
    ProgramFacts,
    Score,
    score_key,
)

MAX_SCORE = 100
MAX_EXTRA_POINTS = 10
"""Points for individual achievements are capped at 10 in total by the admission rules."""

WHAT_IF_STEP = 5
LAST_SCHOOL_GRADE = 11
SCHOOL_YEAR_STARTS_IN_MONTH = 9

_KIND_RANK = {"trial": 0, "predicted": 1, "final": 2}


class Verdict(StrEnum):
    PASSES = "passes"
    FAILS = "fails"
    UNKNOWN = "unknown"
    WITHOUT_EXAMS = "without_exams"


class Reason(StrEnum):
    NO_EXAM_RULES = "no_exam_rules"
    MISSING_SCORE = "missing_score"
    MINIMUM_UNKNOWN = "minimum_unknown"
    BELOW_MINIMUM = "below_minimum"
    BELOW_PASSING = "below_passing"
    PASSING_SCORE_UNKNOWN = "passing_score_unknown"


class BenefitState(StrEnum):
    APPLIED = "applied"
    CONFIRMATION_SCORE_MISSING = "confirmation_score_missing"
    CONFIRMATION_SCORE_LOW = "confirmation_score_low"
    SUBJECT_NOT_REQUIRED = "subject_not_required"


@dataclass(frozen=True, slots=True)
class KnownScore:
    score: int
    basis: str
    """Where the number comes from: ``final``, ``predicted``, ``trial``, ``benefit`` or ``what_if``."""


@dataclass(frozen=True, slots=True)
class SubjectLine:
    """One exam counted towards the total."""

    subject: str
    exam_kind: str
    choice_group: int | None
    score: int | None
    basis: str | None
    min_score: int | None
    passes_minimum: bool | None
    """``None`` when the score or the minimum is unknown."""


@dataclass(frozen=True, slots=True)
class Problem:
    """Why the total is unknown or not enough, with the subjects involved."""

    reason: Reason
    subjects: tuple[str, ...]
    exam_kind: str | None = None
    choice_group: int | None = None


@dataclass(frozen=True, slots=True)
class BenefitLine:
    outcome_id: uuid.UUID
    type: str
    subject: str | None
    state: BenefitState
    confirm_min_score: int | None


@dataclass(frozen=True, slots=True)
class FundingComparison:
    """The gap to last year's passing score for one kind of place."""

    funding: str
    verdict: Verdict
    passing_score: int | None
    passing_year: int | None
    gap: int | None
    """Total minus passing score: negative means points are missing."""
    reasons: tuple[Reason, ...]


@dataclass(frozen=True, slots=True)
class AdmissionResult:
    program_id: uuid.UUID
    total: int | None
    max_total_score: int | None
    """Scale of the program. Totals of programs with different scales are not comparable."""
    rules_year: int | None
    admission_year: int | None
    rules_confirmed: bool
    """Whether the exam rules are already published for the year the person applies in."""
    subjects: tuple[SubjectLine, ...]
    extra_points: int
    without_exams: bool
    problems: tuple[Problem, ...]
    benefits: tuple[BenefitLine, ...]
    comparisons: tuple[FundingComparison, ...]


@dataclass(frozen=True, slots=True)
class VariantAdmission:
    """The admission numbers of one program variant of the goal."""

    variant_id: uuid.UUID
    program_id: uuid.UUID
    funding: str | None
    """The kind of place the person prefers in this variant."""
    result: AdmissionResult


def effective_scores(scores: Iterable[Score]) -> dict[str, KnownScore]:
    """One score per subject: a final one beats a predicted one, which beats a trial one.

    Scores of different kinds are stored apart and a forecast never replaces a fact,
    so the fact wins whenever it exists. Inside one kind the latest score is taken.
    """
    best: dict[str, tuple[tuple[int, date, int], KnownScore]] = {}
    for item in scores:
        rank = (_KIND_RANK.get(item.kind, -1), item.taken_on or date.min, item.score)
        current = best.get(item.subject)
        if current is None or rank > current[0]:
            best[item.subject] = (rank, KnownScore(item.score, item.kind))
    return {subject: known for subject, (_, known) in best.items()}


def admission_year(today: date, *, grade: int | None = None, target_date: date | None = None) -> int:
    """The year the person applies in: the goal's target date, else the summer after the 11th grade."""
    if target_date is not None:
        return target_date.year
    end_of_school_year = today.year + (1 if today.month >= SCHOOL_YEAR_STARTS_IN_MONTH else 0)
    years_left = max(0, LAST_SCHOOL_GRADE - grade) if grade is not None else 0
    return end_of_school_year + years_left


def _confirmed(outcome: OutcomeFacts, scores: Mapping[str, KnownScore]) -> BenefitState:
    """A benefit may need a confirming EGE score in its subject."""
    if outcome.confirm_min_score is None:
        return BenefitState.APPLIED
    known = scores.get(score_key(EXAM_EGE, outcome.subject)) if outcome.subject else None
    if known is None:
        return BenefitState.CONFIRMATION_SCORE_MISSING
    return BenefitState.APPLIED if known.score >= outcome.confirm_min_score else BenefitState.CONFIRMATION_SCORE_LOW


def benefit_applies(outcome: OutcomeFacts, program_id: uuid.UUID) -> bool:
    """Whether the catalog confirms the benefit for this program.

    A diploma that replaces exams (admission without exams, 100 points) counts only where the
    catalog names the program: without one it is not known which programs accept the diploma,
    and an unverified benefit is never counted. Extra points for achievements without a program
    are a general rule and hold everywhere.
    """
    if outcome.program_id is None:
        return outcome.type == OUTCOME_EXTRA_POINTS
    return outcome.program_id == program_id


def _benefits(
    program: ProgramFacts, rules: Sequence[ExamRule], scores: Mapping[str, KnownScore], earned: Sequence[OutcomeFacts]
) -> tuple[BenefitLine, ...]:
    ege_subjects = {rule.subject for rule in rules if rule.exam_kind == EXAM_EGE}
    lines: list[BenefitLine] = []
    for outcome in sorted(earned, key=lambda o: str(o.id)):
        if not benefit_applies(outcome, program.id):
            continue
        if outcome.type not in (OUTCOME_ADMISSION_WITHOUT_EXAMS, OUTCOME_EXAM_100, OUTCOME_EXTRA_POINTS):
            continue
        state = _confirmed(outcome, scores)
        if outcome.type == OUTCOME_EXAM_100 and outcome.subject not in ege_subjects:
            state = BenefitState.SUBJECT_NOT_REQUIRED
        lines.append(BenefitLine(outcome.id, outcome.type, outcome.subject, state, outcome.confirm_min_score))
    return tuple(lines)


def _line(rule: ExamRule, scores: Mapping[str, KnownScore], replaced: frozenset[str]) -> SubjectLine:
    if rule.exam_kind == EXAM_EGE and rule.subject in replaced:
        # The benefit replaces the score with 100; it is not added to the total.
        return SubjectLine(rule.subject, rule.exam_kind, rule.choice_group, MAX_SCORE, "benefit", rule.min_score, True)
    known = scores.get(score_key(rule.exam_kind, rule.subject))
    if known is None:
        return SubjectLine(rule.subject, rule.exam_kind, rule.choice_group, None, None, rule.min_score, None)
    passes = None if rule.min_score is None else known.score >= rule.min_score
    return SubjectLine(
        rule.subject, rule.exam_kind, rule.choice_group, known.score, known.basis, rule.min_score, passes
    )


def _pick_from_group(lines: Sequence[SubjectLine]) -> SubjectLine | None:
    """The best subject of a choice group. Two subjects of one group are never summed."""
    scored = [line for line in lines if line.score is not None]
    if not scored:
        return None

    def rank(line: SubjectLine) -> tuple[int, int, str]:
        minimum = {True: 2, None: 1, False: 0}[line.passes_minimum]
        return (minimum, line.score or 0, line.subject)

    return max(scored, key=rank)


def _counted_subjects(
    rules: Sequence[ExamRule], scores: Mapping[str, KnownScore], replaced: frozenset[str]
) -> tuple[list[SubjectLine], list[Problem]]:
    counted: list[SubjectLine] = []
    problems: list[Problem] = []
    groups: dict[int, list[SubjectLine]] = {}
    for rule in sorted(rules, key=lambda r: (r.choice_group or 0, r.exam_kind, r.subject)):
        line = _line(rule, scores, replaced)
        if rule.choice_group is None:
            counted.append(line)
            if line.score is None:
                problems.append(Problem(Reason.MISSING_SCORE, (rule.subject,), rule.exam_kind))
        else:
            groups.setdefault(rule.choice_group, []).append(line)
    for group, lines in sorted(groups.items()):
        picked = _pick_from_group(lines)
        if picked is None:
            subjects = tuple(line.subject for line in lines)
            problems.append(Problem(Reason.MISSING_SCORE, subjects, choice_group=group))
        else:
            counted.append(picked)
    for line in counted:
        if line.score is None:
            continue
        if line.passes_minimum is None:
            problems.append(Problem(Reason.MINIMUM_UNKNOWN, (line.subject,), line.exam_kind, line.choice_group))
        elif not line.passes_minimum:
            problems.append(Problem(Reason.BELOW_MINIMUM, (line.subject,), line.exam_kind, line.choice_group))
    return counted, problems


def _compare(
    program: ProgramFacts, funding: str, total: int | None, *, without_exams: bool, below_minimum: bool
) -> FundingComparison:
    known = [s for s in program.passing_scores if s.funding == funding and s.passing_score is not None]
    latest = max(known, key=lambda s: s.year, default=None)
    passing = latest.passing_score if latest else None
    year = latest.year if latest else None
    if without_exams:
        return FundingComparison(funding, Verdict.WITHOUT_EXAMS, passing, year, None, ())
    if total is None:
        return FundingComparison(funding, Verdict.UNKNOWN, passing, year, None, ())
    if passing is None:
        return FundingComparison(funding, Verdict.UNKNOWN, None, None, None, (Reason.PASSING_SCORE_UNKNOWN,))
    gap = total - passing
    reasons = tuple(
        reason for reason, holds in ((Reason.BELOW_MINIMUM, below_minimum), (Reason.BELOW_PASSING, gap < 0)) if holds
    )
    return FundingComparison(funding, Verdict.FAILS if reasons else Verdict.PASSES, passing, year, gap, reasons)


def calculate_admission(
    program: ProgramFacts,
    scores: Mapping[str, KnownScore],
    earned: Sequence[OutcomeFacts] = (),
    *,
    fundings: Sequence[str],
    admission_year: int | None = None,
) -> AdmissionResult:
    """The person's total for one program and the gap to last year's passing score.

    ``scores`` is keyed by :func:`score_key`; ``earned`` are olympiad outcomes
    the person already holds. Totals of different programs are never compared here.
    """
    rules_year, rules = program.current_rules()
    benefits = _benefits(program, rules, scores, earned)
    applied = [b for b in benefits if b.state is BenefitState.APPLIED]
    without_exams = any(b.type == OUTCOME_ADMISSION_WITHOUT_EXAMS for b in applied)
    replaced = frozenset(b.subject for b in applied if b.type == OUTCOME_EXAM_100 and b.subject)
    outcomes = {o.id: o for o in earned}
    extra = min(
        MAX_EXTRA_POINTS,
        sum(outcomes[b.outcome_id].points or 0 for b in applied if b.type == OUTCOME_EXTRA_POINTS),
    )

    if rules:
        counted, problems = _counted_subjects(rules, scores, replaced)
    else:
        counted, problems = [], [Problem(Reason.NO_EXAM_RULES, ())]
    blocking = {Reason.NO_EXAM_RULES, Reason.MISSING_SCORE, Reason.MINIMUM_UNKNOWN}
    total = None if any(p.reason in blocking for p in problems) else sum(line.score or 0 for line in counted) + extra
    below_minimum = any(p.reason is Reason.BELOW_MINIMUM for p in problems)

    return AdmissionResult(
        program_id=program.id,
        total=total,
        max_total_score=program.max_total_score,
        rules_year=rules_year,
        admission_year=admission_year,
        rules_confirmed=rules_year is not None and (admission_year is None or rules_year >= admission_year),
        subjects=tuple(counted),
        extra_points=extra,
        without_exams=without_exams,
        problems=tuple(problems),
        benefits=benefits,
        comparisons=tuple(
            _compare(program, funding, total, without_exams=without_exams, below_minimum=below_minimum)
            for funding in fundings
        ),
    )


class WhatIfStepError(InvalidInputError):
    code = "what_if_step"
    detail = "Сдвигать балл можно шагами по 5"


class WhatIfNoScoreError(InvalidInputError):
    code = "what_if_no_score"
    detail = "По этому предмету пока нет балла. Добавь его в профиле, и сценарий заработает"


@dataclass(frozen=True, slots=True)
class WhatIfLine:
    program_id: uuid.UUID
    before: AdmissionResult
    after: AdmissionResult


@dataclass(frozen=True, slots=True)
class WhatIf:
    subject: str
    delta: int
    score_before: int
    score_after: int
    lines: tuple[WhatIfLine, ...]


def what_if(
    programs: Sequence[tuple[ProgramFacts, Sequence[str]]],
    scores: Mapping[str, KnownScore],
    earned: Sequence[OutcomeFacts] = (),
    *,
    subject: str,
    delta: int,
    admission_year: int | None = None,
) -> WhatIf:
    """Shifts the score of one subject and shows the gap for every program of the goal.

    Reads only: the mapping passed in is not changed and nothing is stored.
    ``subject`` is a :func:`score_key`; ``programs`` pairs a program with the fundings to compare.
    """
    if delta == 0 or delta % WHAT_IF_STEP != 0 or abs(delta) > MAX_SCORE:
        raise WhatIfStepError
    base = scores.get(subject)
    if base is None:
        raise WhatIfNoScoreError
    shifted_score = min(MAX_SCORE, max(0, base.score + delta))
    shifted = {**scores, subject: replace(base, score=shifted_score, basis="what_if")}
    lines = tuple(
        WhatIfLine(
            program.id,
            calculate_admission(program, scores, earned, fundings=fundings, admission_year=admission_year),
            calculate_admission(program, shifted, earned, fundings=fundings, admission_year=admission_year),
        )
        for program, fundings in programs
    )
    return WhatIf(subject, delta, base.score, shifted_score, lines)
