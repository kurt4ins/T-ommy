"""Building the plan graph from goal variants, a profile snapshot and a hand-built catalog."""

import random
from dataclasses import replace
from datetime import date
from typing import Any

from tests.planning import world
from tests.planning.world import TODAY, uid
from tnavigator.modules.planning.application.facts import opportunity_facts
from tnavigator.modules.planning.domain.benefit_gaps import BenefitGap, BenefitOffer, GapReason
from tnavigator.modules.planning.domain.builder import (
    BuildRequest,
    ExistingStep,
    FactKind,
    NeedKind,
    PlanDraft,
    build_plan,
)
from tnavigator.modules.planning.domain.facts import OpportunityFacts, OutcomeFacts, Person
from tnavigator.modules.planning.domain.graph import GraphStep
from tnavigator.modules.planning.domain.ownprep import (
    OWN_PREP_KIND,
    own_prep_id,
    own_preparations,
    planning_opportunity_id,
    stored_opportunity_id,
)
from tnavigator.modules.planning.domain.validation import PlanErrorCode, validate_plan
from tnavigator.modules.planning.domain.values import EdgeReason, GoalType, StepStatus, Strategy

FOUR = ("itmo_se", "itmo_ai", "hse_se", "mipt_ami")


def build(
    strategy: Strategy = Strategy.COMBINED,
    *,
    goal: GoalType = GoalType.UNIVERSITY,
    targets: tuple[str, ...] = FOUR,
    person: Person | None = None,
    candidates: tuple[OpportunityFacts, ...] | None = None,
    **kwargs: Any,
) -> PlanDraft:
    kwargs.setdefault("admission_year", world.ADMISSION_YEAR)
    return build_plan(
        BuildRequest(
            goal_type=goal,
            strategy=strategy,
            variants=world.variants(*targets),
            person=person or world.person(hours=14),
            candidates=world.catalog_facts() if candidates is None else candidates,
            today=TODAY,
            **kwargs,
        )
    )


def without(*names: str) -> tuple[OpportunityFacts, ...]:
    return tuple(o for o in world.catalog_facts() if o.title not in names)


def changed(name: str, **changes: Any) -> tuple[OpportunityFacts, ...]:
    return tuple(replace(o, **changes) if o.title == name else o for o in world.catalog_facts())


def steps(draft: PlanDraft) -> dict[str, GraphStep]:
    return {step.title: step for step in draft.graph.steps}


def edges(draft: PlanDraft) -> set[tuple[str, str, EdgeReason]]:
    titles = {step.key: step.title for step in draft.graph.steps}
    return {(titles[e.from_key], titles[e.to_key], e.reason) for e in draft.graph.edges}


def served(draft: PlanDraft, title: str) -> set[str]:
    names = {uid(f"variant.{name}"): name for name in (*world.PROGRAMS, "tbank_internship", "yandex_internship")}
    key = steps(draft)[title].key
    return {names[link.variant_id] for link in draft.graph.links if link.step_key == key}


def existing(name: str, status: StepStatus, **kwargs: Any) -> ExistingStep:
    return ExistingStep(id=uid(f"step.{name}"), opportunity_id=uid(name), status=status, **kwargs)


# --- exams ------------------------------------------------------------------------------------------


def test_exams_strategy_takes_one_step_per_subject() -> None:
    draft = build(Strategy.EXAMS)

    assert set(steps(draft)) == {"course_math", "course_informatics", "course_russian"}
    assert not draft.uncovered


def test_step_for_a_subject_all_programs_need_is_a_shared_node_with_proportional_priority() -> None:
    draft = build(Strategy.EXAMS)

    math = steps(draft)["course_math"]
    assert served(draft, "course_math") == set(FOUR)
    assert (math.serves_variants_count, math.priority) == (4, 40)


def test_priority_grows_with_the_number_of_variants_served() -> None:
    one = steps(build(Strategy.EXAMS, targets=("hse_se",)))["course_math"]
    two = steps(build(Strategy.EXAMS, targets=("hse_se", "itmo_ai")))["course_math"]

    assert (one.priority, two.priority) == (10, 20)


def test_choice_group_is_prepared_through_the_subject_most_programs_accept() -> None:
    draft = build(Strategy.EXAMS, targets=("itmo_se", "mipt_ami", "hse_se"))

    # Informatics is mandatory at hse_se and optional at the other two; physics would serve only two.
    assert served(draft, "course_informatics") == {"itmo_se", "mipt_ami", "hse_se"}


def test_choice_group_follows_the_subject_the_person_already_has_a_score_in() -> None:
    physics_course = world.opportunity(
        "course_physics", "course", deadline=date(2027, 5, 30),
        outcomes=(world.outcome("course_physics.cert", "certificate", subject="physics"),),
    )  # fmt: skip
    person = world.person(scores=(world.exam_score("physics", 82),))

    draft = build(Strategy.EXAMS, targets=("itmo_se",), person=person, candidates=world.catalog_facts(physics_course))

    assert "course_physics" in steps(draft)
    assert "course_informatics" not in steps(draft)


def test_subject_with_a_final_score_needs_no_preparation() -> None:
    person = world.person(scores=(world.exam_score("math", 88, "final"),))

    draft = build(Strategy.EXAMS, person=person)

    assert set(steps(draft)) == {"course_informatics", "course_russian"}


def test_free_course_is_preferred_and_a_paid_one_is_not_offered_to_free_only_people() -> None:
    only_paid = without("course_informatics")

    free_only = build(Strategy.EXAMS, candidates=only_paid)
    ready_to_pay = build(Strategy.EXAMS, candidates=only_paid, person=world.person(paid_prep=True))
    both_available = build(Strategy.EXAMS, person=world.person(paid_prep=True))

    assert "course_informatics_paid" not in steps(free_only)
    assert {n.subject for n in free_only.uncovered} == {"informatics"}
    assert "course_informatics_paid" in steps(ready_to_pay)
    assert "course_informatics" in steps(both_available)


def test_need_without_a_suitable_opportunity_is_reported_not_invented() -> None:
    draft = build(Strategy.EXAMS, targets=("hse_se", "itmo_ai"), candidates=without("course_russian"))

    assert [(n.kind, n.subject) for n in draft.uncovered] == [(NeedKind.EXAM_SUBJECT, "russian")] * 2
    assert {n.variant_id for n in draft.uncovered} == {uid("variant.hse_se"), uid("variant.itmo_ai")}
    assert all(step.opportunity_id is not None for step in draft.graph.steps)


def test_subject_without_a_course_gets_a_step_of_own_preparation_shared_by_the_programs() -> None:
    programs = [v.program for v in world.variants("hse_se", "itmo_ai") if v.program]
    candidates = (*without("course_russian"), *own_preparations(programs))

    draft = build(Strategy.EXAMS, targets=("hse_se", "itmo_ai"), candidates=candidates)

    own = steps(draft)["Подготовка к экзамену: русский язык"]
    assert not draft.uncovered
    assert (own.kind, own.hours_planned, own.serves_variants_count) == (OWN_PREP_KIND, 0, 2)
    assert draft.hours_unknown == (own.key,)  # the effort is not made up
    assert own.opportunity_id == own_prep_id(own.title)
    assert planning_opportunity_id(None, own.kind, own.title) == own.opportunity_id
    assert stored_opportunity_id(own.opportunity_id, own.kind) is None
    # Subjects the catalog has a course for keep that course.
    assert {"course_math", "course_informatics"} <= set(steps(draft))
    assert [s.kind for s in draft.graph.steps].count(OWN_PREP_KIND) == 1


def test_own_preparation_is_offered_for_every_exam_subject_of_the_programs() -> None:
    programs = [v.program for v in world.variants("hse_se", "mipt_ami") if v.program]

    offered = own_preparations(programs)

    assert [o.title for o in offered] == [
        "Подготовка к экзамену: информатика",
        "Подготовка к экзамену: математика",
        "Подготовка к экзамену: физика",
        "Подготовка к экзамену: русский язык",
    ]
    assert len({o.id for o in offered}) == 4


def test_opportunity_with_a_passed_deadline_is_never_chosen() -> None:
    draft = build(Strategy.OLYMPIADS)

    assert "olymp_past" not in steps(draft)


def test_opportunity_for_another_track_or_grade_is_never_chosen() -> None:
    for_seniors = changed("course_math", grade_min=11)
    for_colleges = changed("course_math", audience_track="spo")

    assert "course_math" not in steps(build(Strategy.EXAMS, candidates=for_seniors))
    assert "course_math" not in steps(build(Strategy.EXAMS, candidates=for_colleges))


def test_opportunity_the_catalog_marks_as_open_to_anybody_suits_every_track() -> None:
    """The catalog writes ``any`` for "school and college alike": it must not read as a third, separate track."""
    course = next(o for o in world.OPPORTUNITIES if o.title == "course_math")
    open_to_anybody = opportunity_facts(replace(course, audience_track="any"))
    candidates = tuple(open_to_anybody if o.id == course.id else o for o in world.catalog_facts())

    assert open_to_anybody.audience_track is None
    assert "course_math" in steps(build(Strategy.EXAMS, candidates=candidates))


def test_unpublished_opportunity_is_never_chosen() -> None:
    assert "course_math" not in steps(build(Strategy.EXAMS, candidates=changed("course_math", status="pending")))


# --- olympiads -----------------------------------------------------------------------------------------


def test_olympiad_with_a_benefit_in_two_universities_is_a_shared_node() -> None:
    draft = build(Strategy.OLYMPIADS)

    final = steps(draft)["olymp_vp_final"]
    assert served(draft, "olymp_vp_final") == {"hse_se", "itmo_se"}
    assert (final.serves_variants_count, final.priority) == (2, 20)


def test_olympiads_strategy_covers_every_variant_it_can() -> None:
    draft = build(Strategy.OLYMPIADS)

    assert served(draft, "olymp_itmo") == {"itmo_ai"}
    # Nothing gives 100 points at mipt_ami, so the extra points are what is left for it.
    assert "mipt_ami" in served(draft, "volunteer_points")
    assert not draft.uncovered
    assert not {"course_math", "course_informatics", "course_russian"} & set(steps(draft))


def test_extra_points_alone_are_not_taken_while_stronger_benefits_cover_everything() -> None:
    draft = build(Strategy.OLYMPIADS, targets=("hse_se", "itmo_ai"))

    assert "volunteer_points" not in steps(draft)


def test_variant_without_any_benefit_is_reported() -> None:
    draft = build(Strategy.OLYMPIADS, targets=("mipt_ami",), candidates=without("volunteer_points"))

    assert [(n.kind, n.variant_id) for n in draft.uncovered] == [(NeedKind.BENEFIT, uid("variant.mipt_ami"))]
    assert not draft.graph.steps
    # The only olympiad that would give points there closed its registration: the plan says so.
    assert draft.benefit_gaps == (
        BenefitGap("mipt_ami", (BenefitOffer("olymp_past", GapReason.REGISTRATION_CLOSED, date(2026, 11, 1)),)),
    )


def test_program_the_catalog_has_no_olympiad_for_is_named() -> None:
    draft = build(Strategy.OLYMPIADS, targets=("mipt_ami",), candidates=without("volunteer_points", "olymp_past"))

    assert draft.benefit_gaps == (BenefitGap("mipt_ami", ()),)


def test_olympiad_left_out_of_the_route_says_why() -> None:
    # Extra points from volunteering would cover the program anyway: without them the olympiad is all there is.
    pool = tuple(replace(o, grade_min=11) if o.title == "olymp_itmo" else o for o in without("volunteer_points"))
    draft = build(Strategy.OLYMPIADS, targets=("itmo_ai",), candidates=pool, person=world.person(grade=10))
    taken_out = build(
        Strategy.OLYMPIADS,
        targets=("itmo_ai",),
        candidates=without("volunteer_points"),
        excluded=frozenset({uid("olymp_itmo")}),
    )

    def reasons(gaps: tuple[BenefitGap, ...]) -> dict[str, GapReason]:
        return {offer.title: offer.reason for gap in gaps for offer in gap.offers}

    assert reasons(draft.benefit_gaps)["olymp_itmo"] is GapReason.NOT_FOR_PERSON
    assert reasons(taken_out.benefit_gaps)["olymp_itmo"] is GapReason.EXCLUDED


def test_covered_programs_need_no_explanation() -> None:
    assert build(Strategy.OLYMPIADS).benefit_gaps == ()
    assert build(Strategy.EXAMS).benefit_gaps == ()


def test_final_stage_brings_the_stage_that_invites_to_it() -> None:
    draft = build(Strategy.OLYMPIADS)

    assert ("olymp_vp_qualifying", "olymp_vp_final", EdgeReason.NEXT_STAGE) in edges(draft)
    assert steps(draft)["olymp_vp_qualifying"].week_end < steps(draft)["olymp_vp_final"].week_start


def test_missing_skill_brings_a_step_that_gives_it() -> None:
    draft = build(Strategy.OLYMPIADS)

    assert ("course_algorithms", "olymp_vp_final", EdgeReason.REQUIREMENT) in edges(draft)
    assert steps(draft)["course_algorithms"].week_end < steps(draft)["olymp_vp_final"].week_start


def test_steps_that_prepare_a_shared_node_serve_the_same_variants() -> None:
    draft = build(Strategy.OLYMPIADS)

    assert served(draft, "course_algorithms") == {"hse_se", "itmo_se"}
    assert served(draft, "olymp_vp_qualifying") == {"hse_se", "itmo_se"}
    link = next(link for link in draft.graph.links if link.step_key == steps(draft)["course_algorithms"].key)
    assert link.outcome_id == uid("outcome.course_algorithms.skill")


def test_skill_the_person_already_has_needs_no_step() -> None:
    draft = build(Strategy.OLYMPIADS, person=world.person(hours=14, skills={"algorithms": 2}))

    assert "course_algorithms" not in steps(draft)
    assert "olymp_vp_final" in steps(draft)


def test_unknown_skill_counts_as_zero() -> None:
    draft = build(Strategy.OLYMPIADS, person=world.person(hours=14, skills={"algorithms": 1}))

    assert "course_algorithms" in steps(draft)


def test_opportunity_whose_requirement_cannot_be_closed_is_not_chosen() -> None:
    draft = build(Strategy.OLYMPIADS, targets=("hse_se",), candidates=without("course_algorithms", "volunteer_points"))

    assert not draft.graph.steps
    assert [n.kind for n in draft.uncovered] == [NeedKind.BENEFIT]


def test_stage_already_passed_needs_no_step() -> None:
    person = world.person(
        hours=14, skills={"algorithms": 2}, achievements=(world.achievement("olymp_vp_qualifying", "prize_winner"),)
    )

    draft = build(Strategy.OLYMPIADS, targets=("hse_se",), person=person)

    assert set(steps(draft)) == {"olymp_vp_final"}


def test_course_with_its_own_dates_keeps_them() -> None:
    course = steps(build(Strategy.OLYMPIADS))["course_algorithms"]

    assert (course.week_start, course.week_end) == (date(2027, 1, 11), date(2027, 2, 15))
    assert course.deadline_on == date(2027, 1, 10)
    assert course.hours_planned == 24


def test_combined_strategy_takes_both_routes() -> None:
    combined = set(steps(build(Strategy.COMBINED)))

    assert combined == set(steps(build(Strategy.EXAMS))) | set(steps(build(Strategy.OLYMPIADS)))


def test_earned_benefit_removes_the_need_to_prepare_for_that_exam() -> None:
    person = world.person(achievements=(world.achievement("olymp_itmo", "prize_winner"),))

    draft = build(Strategy.EXAMS, targets=("itmo_ai",), person=person)

    assert set(steps(draft)) == {"course_math", "course_russian"}


def test_every_step_fits_the_weekly_hours_when_there_is_room() -> None:
    draft = build(Strategy.COMBINED)

    loads = draft.graph.week_loads(since=TODAY)
    assert max(loads.values()) <= 14
    assert all(step.week_end <= date(2027, 5, 24) for step in draft.graph.steps)


def test_steps_come_with_the_catalog_deadline_and_hours() -> None:
    math = steps(build(Strategy.EXAMS))["course_math"]

    assert (math.deadline_on, math.hours_planned, math.kind, math.status) == (
        date(2027, 5, 30),
        60,
        "course",
        StepStatus.PLANNED,
    )


def test_unknown_effort_is_planned_as_zero_and_reported() -> None:
    draft = build(Strategy.EXAMS, candidates=changed("course_math", hours_total=None))

    assert steps(draft)["course_math"].hours_planned == 0
    assert draft.hours_unknown == (steps(draft)["course_math"].key,)


def test_effort_is_derived_from_weekly_hours_and_dates() -> None:
    candidates = changed("course_algorithms", hours_total=None)

    assert steps(build(Strategy.OLYMPIADS, candidates=candidates))["course_algorithms"].hours_planned == 24


def test_same_input_gives_the_same_plan_whatever_the_order_of_candidates() -> None:
    shuffled = list(world.catalog_facts())
    random.Random(7).shuffle(shuffled)  # noqa: S311 - a fixed shuffle, not a secret

    assert build(Strategy.COMBINED, candidates=tuple(shuffled)) == build(Strategy.COMBINED)


def test_hours_can_be_overridden_for_a_what_if_more_hours_build() -> None:
    tight = build(Strategy.COMBINED, person=world.person(hours=6))
    roomy = build(Strategy.COMBINED, person=world.person(hours=6), hours_per_week=14)

    assert (tight.hours_per_week, roomy.hours_per_week) == (6, 14)
    assert max(roomy.graph.week_loads(since=TODAY).values()) <= 14
    assert max(tight.graph.week_loads(since=TODAY).values()) > 6


# --- facts not confirmed for the year --------------------------------------------------------------------


def test_rules_of_an_earlier_year_are_listed_as_unconfirmed() -> None:
    draft = build(Strategy.EXAMS, targets=("hse_se",))

    assert [(f.kind, f.ref_id, f.detail) for f in draft.unconfirmed] == [
        (
            FactKind.ADMISSION_RULES,
            uid("hse_se"),
            "Условия 2028 года пока не подтверждены, расчёт по правилам 2026 года",
        )
    ]


def test_rules_of_the_admission_year_are_not_listed() -> None:
    draft = build(Strategy.EXAMS, targets=("hse_se",), admission_year=2026)

    assert draft.unconfirmed == ()


def test_stale_opportunity_is_listed_as_unconfirmed() -> None:
    course = build(Strategy.EXAMS, admission_year=2026, candidates=changed("course_math", is_stale=True))
    olympiad = build(Strategy.OLYMPIADS, admission_year=2026, candidates=changed("olymp_itmo", is_stale=True))

    assert [(f.kind, f.title) for f in course.unconfirmed] == [(FactKind.DEADLINE, "course_math")]
    assert [(f.kind, f.title) for f in olympiad.unconfirmed] == [(FactKind.BENEFIT, "olymp_itmo")]


def test_step_without_a_date_is_listed_as_unconfirmed() -> None:
    draft = build(Strategy.EXAMS, admission_year=2026, candidates=changed("course_math", deadline_on=None))

    assert [(f.kind, f.title, f.detail) for f in draft.unconfirmed] == [
        (FactKind.DEADLINE, "course_math", "Срок неизвестен")
    ]


# --- internship --------------------------------------------------------------------------------------------

STUDENT = world.person(track="spo", grade=3, hours=10)
INTERNSHIPS = ("tbank_internship", "yandex_internship")


def test_internship_goal_builds_the_chain_to_each_internship() -> None:
    draft = build(goal=GoalType.INTERNSHIP, targets=INTERNSHIPS, person=STUDENT)

    assert set(steps(draft)) == {
        "course_python", "course_sql", "tbank_test", "tbank_internship", "yandex_internship",
    }  # fmt: skip
    assert edges(draft) == {
        ("course_python", "tbank_test", EdgeReason.REQUIREMENT),
        ("tbank_test", "tbank_internship", EdgeReason.NEXT_STAGE),
        ("course_sql", "tbank_internship", EdgeReason.REQUIREMENT),
        ("course_python", "yandex_internship", EdgeReason.REQUIREMENT),
    }
    assert not draft.uncovered


def test_course_needed_for_both_internships_is_a_shared_node() -> None:
    draft = build(goal=GoalType.INTERNSHIP, targets=INTERNSHIPS, person=STUDENT)

    assert served(draft, "course_python") == set(INTERNSHIPS)
    assert steps(draft)["course_python"].priority == 20
    assert steps(draft)["course_sql"].priority == 10


def test_internship_itself_is_a_milestone_in_the_week_of_its_deadline() -> None:
    target = steps(build(goal=GoalType.INTERNSHIP, targets=INTERNSHIPS, person=STUDENT))["tbank_internship"]

    assert (target.hours_planned, target.week_start, target.deadline_on) == (0, date(2027, 4, 19), date(2027, 4, 20))


def test_internship_that_is_closed_is_reported() -> None:
    draft = build(
        goal=GoalType.INTERNSHIP,
        targets=INTERNSHIPS,
        person=STUDENT,
        candidates=changed("yandex_internship", status="archived"),
    )

    assert [(n.kind, n.variant_id) for n in draft.uncovered] == [(NeedKind.TARGET, uid("variant.yandex_internship"))]
    assert "yandex_internship" not in steps(draft)
    assert served(draft, "course_python") == {"tbank_internship"}


def test_goal_with_a_skill_nothing_gives_still_gets_a_route_and_the_gap_is_named() -> None:
    level_one = OutcomeFacts(id=uid("outcome.course_python.skill"), type="skill", skill_code="python", level=1)
    weaker = changed("course_python", outcomes=(level_one,))

    draft = build(goal=GoalType.INTERNSHIP, targets=("yandex_internship",), person=STUDENT, candidates=weaker)

    # The course that brings the person closest is in the plan, the missing level is reported, not hidden.
    assert edges(draft) == {("course_python", "yandex_internship", EdgeReason.REQUIREMENT)}
    assert [(n.kind, n.variant_id, n.subject, n.level) for n in draft.uncovered] == [
        (NeedKind.SKILL, uid("variant.yandex_internship"), "python", 2)
    ]
    assert [(f.kind, f.title) for f in draft.unconfirmed] == [(FactKind.REQUIREMENT, "yandex_internship")]
    facts = {o.id: o for o in weaker}
    strict = validate_plan(draft.graph, opportunities=facts, person=STUDENT, today=TODAY, hours_per_week=10)
    aware = validate_plan(
        draft.graph,
        opportunities=facts,
        person=STUDENT,
        today=TODAY,
        hours_per_week=10,
        open_gaps={(uid("yandex_internship"), "python")},
    )
    assert [e.code for e in strict] == [PlanErrorCode.UNMET_REQUIREMENT]
    assert aware == []


def test_step_on_the_way_is_never_taken_with_an_open_skill_gap() -> None:
    """Only the goal itself may have a named gap: a test that needs a skill nothing gives stays out."""
    draft = build(
        goal=GoalType.INTERNSHIP, targets=("tbank_internship",), person=STUDENT, candidates=without("course_python")
    )

    assert [n.kind for n in draft.uncovered] == [NeedKind.TARGET]
    assert not draft.graph.steps


def test_requirement_about_the_person_cannot_be_closed_by_a_step() -> None:
    first_year = world.person(track="spo", grade=1)

    draft = build(goal=GoalType.INTERNSHIP, targets=("tbank_internship",), person=first_year)

    assert [n.kind for n in draft.uncovered] == [NeedKind.TARGET]


# --- exploration -------------------------------------------------------------------------------------------


def test_exploration_takes_three_light_steps_in_different_directions() -> None:
    draft = build(Strategy.CUSTOM, goal=GoalType.EXPLORATION, targets=())

    chosen = steps(draft)
    assert len(chosen) == 3
    assert len({step.kind for step in chosen.values()}) == 3
    assert "meetup" in chosen  # three hours: the lightest thing in the catalog
    assert not draft.graph.links
    assert not draft.graph.edges


def test_exploration_takes_nothing_that_needs_preparation() -> None:
    draft = build(Strategy.CUSTOM, goal=GoalType.EXPLORATION, targets=(), person=STUDENT)

    assert not {"tbank_test", "olymp_vp_final", "yandex_internship"} & set(steps(draft))


def test_exploration_skips_what_the_person_disliked_and_prefers_what_they_liked() -> None:
    draft = build(
        Strategy.CUSTOM,
        goal=GoalType.EXPLORATION,
        targets=(),
        excluded=frozenset({uid("meetup")}),
        preferred=frozenset({uid("course_russian")}),
    )

    assert "meetup" not in steps(draft)
    assert "course_russian" in steps(draft)


def test_exploration_with_an_empty_catalog_reports_it() -> None:
    draft = build(Strategy.CUSTOM, goal=GoalType.EXPLORATION, targets=(), candidates=())

    assert [n.kind for n in draft.uncovered] == [NeedKind.EXPLORATION]


# --- steps the plan already has --------------------------------------------------------------------------------


def test_new_steps_are_listed_and_existing_ones_keep_their_id() -> None:
    draft = build(Strategy.EXAMS, existing=(existing("course_math", StepStatus.PLANNED),))

    assert steps(draft)["course_math"].key == uid("step.course_math")
    assert draft.new_keys == {uid("course_informatics"), uid("course_russian")}


def test_finished_step_stays_with_its_weeks_and_takes_no_hours() -> None:
    weeks = (date(2026, 10, 5), date(2026, 11, 9))
    done = existing("course_math", StepStatus.DONE, slot=weeks, hours_planned=60)

    draft = build(Strategy.EXAMS, existing=(done,))

    math = steps(draft)["course_math"]
    assert (math.status, math.week_start, math.week_end) == (StepStatus.DONE, *weeks)
    assert steps(draft)["course_informatics"].week_start == TODAY
    assert draft.graph.week_loads(since=TODAY).get(TODAY, 0) <= 14


def test_finished_step_stays_even_when_its_deadline_has_passed() -> None:
    done = existing("course_math", StepStatus.DONE)

    draft = build(Strategy.EXAMS, existing=(done,), candidates=changed("course_math", deadline_on=date(2026, 11, 1)))

    assert steps(draft)["course_math"].status is StepStatus.DONE


def test_finished_step_closes_the_requirement_of_the_next_one() -> None:
    done = existing("course_algorithms", StepStatus.DONE, slot=(date(2026, 10, 5), date(2026, 11, 9)))

    draft = build(Strategy.OLYMPIADS, targets=("hse_se",), existing=(done,))

    assert steps(draft)["course_algorithms"].status is StepStatus.DONE
    assert ("course_algorithms", "olymp_vp_final", EdgeReason.REQUIREMENT) in edges(draft)


def test_passed_stage_stays_in_the_graph_as_done() -> None:
    passed = existing("olymp_vp_qualifying", StepStatus.DONE, result="prize_winner")

    draft = build(Strategy.OLYMPIADS, targets=("hse_se",), existing=(passed,))

    assert steps(draft)["olymp_vp_qualifying"].status is StepStatus.DONE
    assert "olymp_vp_final" in steps(draft)


def test_stage_taken_without_the_needed_result_closes_the_way_further() -> None:
    not_passed = existing("olymp_vp_qualifying", StepStatus.DONE, result="participant")

    draft = build(
        Strategy.OLYMPIADS, targets=("hse_se",), existing=(not_passed,), candidates=without("volunteer_points")
    )

    assert "olymp_vp_final" not in steps(draft)
    assert [n.kind for n in draft.uncovered] == [NeedKind.BENEFIT]


def test_failed_step_is_not_offered_again() -> None:
    failed = existing("tbank_test", StepStatus.FAILED)

    draft = build(goal=GoalType.INTERNSHIP, targets=INTERNSHIPS, person=STUDENT, existing=(failed,))

    assert "tbank_test" not in steps(draft)
    assert "tbank_internship" not in steps(draft)
    assert [(n.kind, n.variant_id) for n in draft.uncovered] == [(NeedKind.TARGET, uid("variant.tbank_internship"))]
    assert {"course_python", "yandex_internship"} <= set(steps(draft))


def test_step_in_progress_stays_whatever_the_strategy() -> None:
    started = existing("olymp_itmo", StepStatus.IN_PROGRESS, slot=(date(2026, 12, 7), date(2026, 12, 21)))

    draft = build(Strategy.EXAMS, existing=(started,), keep_schedule=frozenset({started.id}))

    olympiad = steps(draft)["olymp_itmo"]
    assert (olympiad.status, olympiad.week_start, olympiad.week_end) == (
        StepStatus.IN_PROGRESS,
        date(2026, 12, 7),
        date(2026, 12, 21),
    )
    assert served(draft, "olymp_itmo") == {"itmo_ai"}
    assert not draft.not_needed


def test_step_in_progress_that_leads_to_no_variant_is_marked_not_needed() -> None:
    started = existing("olymp_itmo", StepStatus.IN_PROGRESS)

    draft = build(Strategy.EXAMS, targets=("hse_se",), existing=(started,))

    assert "olymp_itmo" not in steps(draft)
    assert draft.not_needed == (started.id,)


def test_started_course_is_reused_when_a_skill_is_needed() -> None:
    other = world.opportunity(
        "course_algorithms_short", "course", hours=8, deadline=date(2027, 2, 1),
        outcomes=(world.outcome("course_algorithms_short.skill", "skill", skill="algorithms", level=2),),
    )  # fmt: skip
    candidates = (*world.catalog_facts(), opportunity_facts(other))
    started = existing("course_algorithms", StepStatus.IN_PROGRESS)

    fresh = build(Strategy.OLYMPIADS, targets=("hse_se",), candidates=candidates)
    with_started = build(Strategy.OLYMPIADS, targets=("hse_se",), candidates=candidates, existing=(started,))

    assert "course_algorithms_short" in steps(fresh)
    assert "course_algorithms" in steps(with_started)
    assert "course_algorithms_short" not in steps(with_started)


def test_excluded_opportunity_is_replaced_by_another_one() -> None:
    draft = build(Strategy.EXAMS, person=world.person(paid_prep=True), excluded=frozenset({uid("course_informatics")}))

    assert "course_informatics_paid" in steps(draft)
