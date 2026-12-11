"""Admission calculation: the rules of the spec, one behaviour per test. No database, no model."""

from dataclasses import replace
from datetime import date

import pytest

from tests.planning import world
from tnavigator.modules.planning.application.facts import opportunity_facts
from tnavigator.modules.planning.domain.admission import (
    AdmissionResult,
    BenefitState,
    KnownScore,
    Reason,
    Verdict,
    WhatIf,
    WhatIfNoScoreError,
    WhatIfStepError,
    admission_year,
    calculate_admission,
    effective_scores,
    what_if,
)
from tnavigator.modules.planning.domain.facts import OutcomeFacts, Score, earned_outcomes

BOTH = ("budget", "paid")


def calculate(
    program: str, scores: dict[str, int], *, earned: tuple[OutcomeFacts, ...] = (), fundings: tuple[str, ...] = BOTH
) -> AdmissionResult:
    known = effective_scores(Score(subject, score, "final") for subject, score in scores.items())
    return calculate_admission(world.programs(program)[program], known, earned, fundings=fundings, admission_year=2027)


def earned_with(olympiad: str, result: str) -> tuple[OutcomeFacts, ...]:
    person = world.person(achievements=(world.achievement(olympiad, result),))
    return earned_outcomes(person, {o.id: o for o in world.catalog_facts()})


def test_total_is_the_sum_of_mandatory_exams_and_gap_is_counted_from_last_years_passing_score() -> None:
    result = calculate("hse_se", {"math": 90, "russian": 85, "informatics": 95})

    assert result.total == 270
    budget, paid = result.comparisons
    assert (budget.funding, budget.passing_score, budget.passing_year, budget.gap) == ("budget", 295, 2026, -25)
    assert (budget.verdict, budget.reasons) == (Verdict.FAILS, (Reason.BELOW_PASSING,))
    assert (paid.funding, paid.passing_score, paid.gap, paid.verdict) == ("paid", 250, 20, Verdict.PASSES)


def test_one_subject_with_the_best_score_is_taken_from_a_choice_group() -> None:
    result = calculate("itmo_se", {"math": 80, "russian": 80, "informatics": 70, "physics": 90})

    assert result.total == 250  # 80 + 80 + 90, informatics and physics are not summed
    assert [line.subject for line in result.subjects if line.choice_group == 1] == ["physics"]


def test_choice_group_prefers_a_subject_that_passes_its_minimum() -> None:
    result = calculate("itmo_se", {"math": 80, "russian": 80, "informatics": 60, "physics": 54})

    assert [line.subject for line in result.subjects if line.choice_group == 1] == ["informatics"]
    assert not result.problems


def test_one_known_subject_is_enough_for_a_choice_group() -> None:
    result = calculate("itmo_se", {"math": 80, "russian": 80, "informatics": 70})

    assert result.total == 230


def test_university_own_test_is_a_separate_exam_with_its_own_minimum() -> None:
    scores = {"math": 90, "russian": 80, "informatics": 85, "internal:math": 40}

    result = calculate("cu_dvi", scores)

    internal = next(line for line in result.subjects if line.exam_kind == "internal")
    assert (internal.subject, internal.score, internal.min_score, internal.passes_minimum) == ("math", 40, 45, False)
    assert result.total == 295
    assert result.max_total_score == 400
    assert [(p.reason, p.subjects, p.exam_kind) for p in result.problems] == [
        (Reason.BELOW_MINIMUM, ("math",), "internal")
    ]


def test_ege_score_does_not_stand_in_for_the_university_own_test() -> None:
    result = calculate("cu_dvi", {"math": 90, "russian": 80, "informatics": 85})

    assert result.total is None
    assert [(p.reason, p.subjects, p.exam_kind) for p in result.problems] == [
        (Reason.MISSING_SCORE, ("math",), "internal")
    ]


def test_subject_minimum_and_total_below_passing_are_different_reasons() -> None:
    below_minimum = calculate("hse_se", {"math": 69, "russian": 100, "informatics": 100}, fundings=("paid",))
    below_passing = calculate("hse_se", {"math": 70, "russian": 60, "informatics": 70}, fundings=("paid",))

    # 269 is above the paid passing score of 250, and still the minimum in maths is not met.
    assert below_minimum.comparisons[0].gap == 19
    assert below_minimum.comparisons[0].verdict is Verdict.FAILS
    assert below_minimum.comparisons[0].reasons == (Reason.BELOW_MINIMUM,)
    assert below_passing.comparisons[0].reasons == (Reason.BELOW_PASSING,)
    assert not below_passing.problems


def test_both_reasons_are_reported_together() -> None:
    result = calculate("hse_se", {"math": 50, "russian": 60, "informatics": 70}, fundings=("budget",))

    assert result.comparisons[0].reasons == (Reason.BELOW_MINIMUM, Reason.BELOW_PASSING)


def test_missing_score_makes_the_result_unknown_without_total_or_gap() -> None:
    result = calculate("hse_se", {"math": 90, "russian": 85})

    assert result.total is None
    assert [(p.reason, p.subjects) for p in result.problems] == [(Reason.MISSING_SCORE, ("informatics",))]
    assert all(c.verdict is Verdict.UNKNOWN and c.gap is None for c in result.comparisons)
    # Last year's passing score is still shown: it is a fact about the program.
    assert result.comparisons[0].passing_score == 295


def test_missing_score_in_a_choice_group_names_all_its_subjects() -> None:
    result = calculate("itmo_se", {"math": 90, "russian": 85})

    assert [(p.reason, p.subjects, p.choice_group) for p in result.problems] == [
        (Reason.MISSING_SCORE, ("informatics", "physics"), 1)
    ]


def test_unknown_minimum_makes_the_result_unknown() -> None:
    program = world.programs("hse_se")["hse_se"]
    rules = tuple(replace(r, min_score=None) if r.subject == "math" else r for r in program.exam_rules)
    scores = effective_scores(Score(s, 90, "final") for s in ("math", "russian", "informatics"))

    result = calculate_admission(replace(program, exam_rules=rules), scores, fundings=("budget",))

    assert result.total is None
    assert [(p.reason, p.subjects) for p in result.problems] == [(Reason.MINIMUM_UNKNOWN, ("math",))]
    assert result.comparisons[0].verdict is Verdict.UNKNOWN


def test_program_without_exam_rules_is_unknown() -> None:
    program = replace(world.programs("hse_se")["hse_se"], exam_rules=())

    result = calculate_admission(program, {}, fundings=("budget",))

    assert result.total is None
    assert [p.reason for p in result.problems] == [Reason.NO_EXAM_RULES]
    assert result.rules_confirmed is False


def test_unknown_passing_score_keeps_the_total_but_gives_no_gap() -> None:
    program = replace(world.programs("hse_se")["hse_se"], passing_scores=())
    scores = effective_scores(Score(s, 90, "final") for s in ("math", "russian", "informatics"))

    result = calculate_admission(program, scores, fundings=("budget",))

    assert result.total == 270
    comparison = result.comparisons[0]
    assert (comparison.verdict, comparison.gap, comparison.reasons) == (
        Verdict.UNKNOWN,
        None,
        (Reason.PASSING_SCORE_UNKNOWN,),
    )


def test_budget_and_paid_use_their_own_latest_year() -> None:
    result = calculate("itmo_se", {"math": 90, "russian": 90, "informatics": 90})

    assert [(c.funding, c.passing_score, c.passing_year, c.gap) for c in result.comparisons] == [
        ("budget", 280, 2026, -10),
        ("paid", 230, 2026, 40),
    ]


def test_only_requested_fundings_are_compared() -> None:
    result = calculate("itmo_se", {"math": 90, "russian": 90, "informatics": 90}, fundings=("budget",))

    assert [c.funding for c in result.comparisons] == ["budget"]


def test_rules_year_is_reported_and_marked_unconfirmed_for_a_later_admission_year() -> None:
    result = calculate("hse_se", {"math": 90, "russian": 85, "informatics": 95})

    assert (result.rules_year, result.admission_year, result.rules_confirmed) == (2026, 2027, False)


def test_rules_of_the_admission_year_are_confirmed() -> None:
    program = world.programs("hse_se")["hse_se"]
    rules = tuple(replace(r, year=2027) for r in program.exam_rules)

    result = calculate_admission(replace(program, exam_rules=rules), {}, fundings=(), admission_year=2027)

    assert result.rules_confirmed is True


def test_only_the_latest_year_of_exam_rules_is_used() -> None:
    program = world.programs("hse_se")["hse_se"]
    old = tuple(replace(r, year=2025, min_score=99) for r in program.exam_rules)
    scores = effective_scores(Score(s, 90, "final") for s in ("math", "russian", "informatics"))

    result = calculate_admission(replace(program, exam_rules=old + program.exam_rules), scores, fundings=())

    assert result.rules_year == 2026
    assert len(result.subjects) == 3
    assert not result.problems


# --- olympiad benefits ---------------------------------------------------------------------


def test_benefit_replaces_the_subject_score_with_100_and_is_not_added() -> None:
    earned = earned_with("olymp_itmo", "prize_winner")

    result = calculate("itmo_ai", {"math": 80, "russian": 80, "informatics": 70}, earned=earned)

    informatics = next(line for line in result.subjects if line.subject == "informatics")
    assert (informatics.score, informatics.basis) == (100, "benefit")
    assert result.total == 260


def test_benefit_works_without_an_exam_score_when_no_confirmation_is_needed() -> None:
    earned = earned_with("olymp_itmo", "winner")

    result = calculate("itmo_ai", {"math": 80, "russian": 80}, earned=earned)

    assert result.total == 260


def test_benefit_of_a_lower_diploma_level_is_not_earned() -> None:
    assert earned_with("olymp_itmo", "participant") == ()


def test_benefit_needs_its_confirming_score() -> None:
    earned = earned_with("olymp_vp_final", "prize_winner")

    confirmed = calculate("hse_se", {"math": 80, "russian": 80, "informatics": 75}, earned=earned)
    too_low = calculate("hse_se", {"math": 80, "russian": 80, "informatics": 74}, earned=earned)
    no_score = calculate("hse_se", {"math": 80, "russian": 80}, earned=earned)

    assert confirmed.total == 260
    assert confirmed.benefits[0].state is BenefitState.APPLIED
    assert too_low.total == 234
    assert too_low.benefits[0].state is BenefitState.CONFIRMATION_SCORE_LOW
    assert no_score.total is None
    assert no_score.benefits[0].state is BenefitState.CONFIRMATION_SCORE_MISSING


def test_benefit_holds_only_in_its_own_program() -> None:
    earned = earned_with("olymp_itmo", "prize_winner")  # the benefit is for itmo_ai

    result = calculate("hse_se", {"math": 80, "russian": 80, "informatics": 70}, earned=earned)

    assert result.total == 230
    assert result.benefits == ()


def test_diploma_without_a_named_program_is_not_counted_anywhere() -> None:
    """The catalog knows the olympiad gives benefits but not which programs accept it: nothing is assumed."""
    unbound = (
        OutcomeFacts(id=world.uid("unbound.bvi"), type="admission_without_exams", condition="prize_winner"),
        OutcomeFacts(id=world.uid("unbound.100"), type="exam_100", condition="prize_winner", subject="informatics"),
    )

    result = calculate("hse_se", {"math": 80, "russian": 80, "informatics": 80}, earned=unbound)

    assert (result.total, result.without_exams, result.benefits) == (240, False, ())


def test_extra_points_without_a_program_hold_everywhere() -> None:
    general = (OutcomeFacts(id=world.uid("general.points"), type="extra_points", points=4),)

    result = calculate("hse_se", {"math": 80, "russian": 80, "informatics": 80}, earned=general)

    assert (result.total, result.extra_points) == (244, 4)


def test_benefit_in_a_choice_group_makes_that_subject_the_best() -> None:
    earned = earned_with("olymp_vp_final", "prize_winner")  # also gives 100 in informatics at itmo_se

    result = calculate("itmo_se", {"math": 80, "russian": 80, "physics": 95}, earned=earned)

    assert result.total == 260
    assert [line.subject for line in result.subjects if line.choice_group == 1] == ["informatics"]


def test_winner_gets_admission_without_exams_when_confirmed() -> None:
    earned = earned_with("olymp_vp_final", "winner")

    result = calculate("hse_se", {"math": 70, "russian": 60, "informatics": 80}, earned=earned)

    assert result.without_exams is True
    assert all(c.verdict is Verdict.WITHOUT_EXAMS and c.gap is None for c in result.comparisons)


def test_admission_without_exams_is_not_given_without_confirmation() -> None:
    earned = earned_with("olymp_vp_final", "winner")

    result = calculate("hse_se", {"math": 70, "russian": 60, "informatics": 74}, earned=earned)

    assert result.without_exams is False
    assert result.total == 204


def test_extra_points_are_added_and_capped_at_ten() -> None:
    person = world.person(
        achievements=(
            world.achievement("olymp_past", "participant"),
            world.achievement("volunteer_points", "participant"),
        )
    )
    extra = world.opportunity("gto", "event", outcomes=(world.outcome("gto.points", "extra_points", points=5),))
    catalog = {o.id: o for o in world.catalog_facts(extra)}
    two = earned_outcomes(person, catalog)
    three = (*two, opportunity_facts(extra).outcomes[0])
    scores = {"math": 80, "russian": 80, "informatics": 80}

    assert calculate("hse_se", scores, earned=two).total == 249
    assert calculate("hse_se", scores, earned=two).extra_points == 9
    assert calculate("hse_se", scores, earned=three).total == 250


# --- which score counts -----------------------------------------------------------------------


def test_final_score_wins_over_predicted_and_trial() -> None:
    scores = effective_scores(
        [
            Score("math", 95, "predicted", date(2027, 5, 1)),
            Score("math", 72, "final", date(2027, 6, 1)),
            Score("math", 88, "trial", date(2027, 4, 1)),
        ]
    )

    assert (scores["math"].score, scores["math"].basis) == (72, "final")


def test_predicted_score_is_used_until_there_is_a_final_one() -> None:
    scores = effective_scores([Score("math", 60, "trial"), Score("math", 80, "predicted")])

    assert (scores["math"].score, scores["math"].basis) == (80, "predicted")


def test_latest_trial_score_is_taken() -> None:
    scores = effective_scores(
        [Score("math", 80, "trial", date(2026, 10, 1)), Score("math", 65, "trial", date(2026, 12, 1))]
    )

    assert scores["math"].score == 65


def test_basis_of_each_score_is_reported() -> None:
    program = world.programs("hse_se")["hse_se"]
    scores = effective_scores(
        [Score("math", 80, "trial"), Score("russian", 80, "final"), Score("informatics", 80, "predicted")]
    )

    result = calculate_admission(program, scores, fundings=())

    assert {line.subject: line.basis for line in result.subjects} == {
        "math": "trial",
        "russian": "final",
        "informatics": "predicted",
    }


@pytest.mark.parametrize(
    ("today", "grade", "expected"),
    [
        (date(2026, 12, 14), 10, 2028),
        (date(2026, 12, 14), 11, 2027),
        (date(2027, 3, 1), 11, 2027),
        (date(2027, 3, 1), 9, 2029),
        (date(2027, 9, 1), 11, 2028),
    ],
)
def test_admission_year_follows_the_grade(today: date, grade: int, expected: int) -> None:
    assert admission_year(today, grade=grade) == expected


def test_admission_year_prefers_the_goal_target_date() -> None:
    assert admission_year(date(2026, 12, 14), grade=9, target_date=date(2030, 7, 1)) == 2030


# --- "what if" ------------------------------------------------------------------------------------


def what_if_math(delta: int, scores: dict[str, int] | None = None) -> tuple[dict[str, KnownScore], WhatIf]:
    known = effective_scores(
        Score(subject, score, "trial")
        for subject, score in (scores or {"math": 85, "russian": 80, "informatics": 90}).items()
    )
    programs = [(p, BOTH) for p in world.programs("hse_se", "itmo_ai").values()]
    return known, what_if(programs, known, subject="math", delta=delta)


def test_what_if_shows_the_gap_for_every_program_of_the_goal() -> None:
    _, scenario = what_if_math(-15)

    assert (scenario.score_before, scenario.score_after) == (85, 70)
    hse, itmo = scenario.lines
    assert (hse.before.comparisons[0].gap, hse.after.comparisons[0].gap) == (-40, -55)
    assert (itmo.before.comparisons[0].gap, itmo.after.comparisons[0].gap) == (-35, -50)
    assert (itmo.before.comparisons[1].gap, itmo.after.comparisons[1].gap) == (15, 0)


def test_what_if_changes_nothing_in_the_scores_it_was_given() -> None:
    known, _ = what_if_math(10)

    assert (known["math"].score, known["math"].basis) == (85, "trial")


def test_what_if_can_reveal_a_failed_minimum() -> None:
    _, scenario = what_if_math(-20)

    hse = scenario.lines[0]
    assert [p.reason for p in hse.after.problems] == [Reason.BELOW_MINIMUM]
    assert not hse.before.problems


def test_what_if_score_stays_between_0_and_100() -> None:
    _, scenario = what_if_math(20)

    assert scenario.score_after == 100


def test_what_if_can_lose_a_benefit_that_needs_a_confirming_score() -> None:
    known = effective_scores(Score(s, 75, "trial") for s in ("math", "russian", "informatics"))
    programs = [(world.programs("hse_se")["hse_se"], ("budget",))]

    scenario = what_if(programs, known, earned_with("olymp_vp_final", "prize_winner"), subject="informatics", delta=-5)

    assert scenario.lines[0].before.total == 250
    assert scenario.lines[0].after.total == 220


@pytest.mark.parametrize("delta", [0, 3, -7, 105])
def test_what_if_moves_in_steps_of_five(delta: int) -> None:
    with pytest.raises(WhatIfStepError):
        what_if_math(delta)


def test_what_if_needs_a_score_to_shift() -> None:
    with pytest.raises(WhatIfNoScoreError):
        what_if_math(5, {"russian": 80})
