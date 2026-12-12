"""The plan validator: every kind of error it reports, with the data the agent needs to fix it."""

from dataclasses import replace
from datetime import date, timedelta
from typing import Any

from tests.planning import world
from tests.planning.world import TODAY, uid
from tnavigator.modules.planning.domain.builder import BuildRequest, build_plan
from tnavigator.modules.planning.domain.facts import OpportunityFacts, Person
from tnavigator.modules.planning.domain.graph import GraphEdge, GraphStep, PlanGraph
from tnavigator.modules.planning.domain.validation import PlanError, PlanErrorCode, validate_plan
from tnavigator.modules.planning.domain.values import EdgeReason, GoalType, StepStatus, Strategy

WEEK = timedelta(days=7)
STUDENT = world.person(track="spo", grade=3, hours=10)


def facts(*changes: tuple[str, dict[str, Any]]) -> dict[Any, OpportunityFacts]:
    patch = dict(changes)
    return {o.id: replace(o, **patch.get(o.title, {})) for o in world.catalog_facts()}


def step(name: str, start: int = 0, weeks: int = 1, **kwargs: Any) -> GraphStep:
    """A step for the catalog opportunity of this name, scheduled ``start`` weeks from now."""
    opportunity = facts()[uid(name)]
    defaults: dict[str, Any] = {
        "key": uid(f"step.{name}"),
        "opportunity_id": opportunity.id,
        "kind": opportunity.kind,
        "title": name,
        "status": StepStatus.PLANNED,
        "week_start": TODAY + WEEK * start,
        "week_end": TODAY + WEEK * (start + weeks - 1),
        "deadline_on": opportunity.due_on,
        "hours_planned": 4,
    }
    return GraphStep(**(defaults | kwargs))


def edge(first: str, then: str, reason: EdgeReason = EdgeReason.REQUIREMENT) -> GraphEdge:
    return GraphEdge(uid(f"step.{first}"), uid(f"step.{then}"), reason)


def check(
    *steps: GraphStep,
    edges: tuple[GraphEdge, ...] = (),
    person: Person = STUDENT,
    catalog: dict[Any, OpportunityFacts] | None = None,
    hours: int = 10,
    today: date = TODAY,
) -> list[PlanError]:
    return validate_plan(
        PlanGraph(steps=steps, edges=edges),
        opportunities=facts() if catalog is None else catalog,
        person=person,
        today=today,
        hours_per_week=hours,
    )


def codes(errors: list[PlanError]) -> list[PlanErrorCode]:
    return [error.code for error in errors]


def test_plan_built_by_the_builder_passes() -> None:
    request = BuildRequest(
        goal_type=GoalType.INTERNSHIP,
        strategy=Strategy.COMBINED,
        variants=world.variants("tbank_internship", "yandex_internship"),
        person=STUDENT,
        candidates=world.catalog_facts(),
        today=TODAY,
    )

    draft = build_plan(request)

    assert check(*draft.graph.steps, edges=draft.graph.edges) == []


def test_deadline_in_the_past() -> None:
    errors = check(step("course_sql"), today=date(2027, 3, 2))

    assert codes(errors) == [PlanErrorCode.DEADLINE_IN_PAST]
    assert errors[0].step_key == uid("step.course_sql")
    assert errors[0].details == {"deadline_on": "2027-03-01"}


def test_deadline_today_is_still_fine() -> None:
    assert check(step("course_sql", start=-1), today=date(2027, 3, 1)) == []


def test_finished_step_with_a_past_deadline_is_fine() -> None:
    done = step("course_sql", status=StepStatus.DONE)

    assert check(done, today=date(2027, 6, 1)) == []


def test_deadline_that_differs_from_the_catalog() -> None:
    errors = check(step("course_sql", deadline_on=date(2027, 3, 15)))

    assert codes(errors) == [PlanErrorCode.DEADLINE_CHANGED]
    assert errors[0].details == {"plan": "2027-03-15", "catalog": "2027-03-01"}


def test_deadline_that_passed_in_the_catalog_but_not_in_the_plan() -> None:
    errors = check(step("course_sql"), catalog=facts(("course_sql", {"deadline_on": date(2026, 12, 1)})))

    assert set(codes(errors)) == {
        PlanErrorCode.DEADLINE_CHANGED,
        PlanErrorCode.DEADLINE_IN_PAST,
        PlanErrorCode.OUTSIDE_DATES,  # the work is still planned for this week, after the new date
    }


def test_unknown_opportunity() -> None:
    ghost = step("course_sql", opportunity_id=uid("no-such-thing"))

    errors = check(ghost)

    assert codes(errors) == [PlanErrorCode.UNKNOWN_OPPORTUNITY]
    assert errors[0].details == {"opportunity_id": str(uid("no-such-thing"))}


def test_opportunity_that_is_no_longer_published() -> None:
    errors = check(step("course_sql"), catalog=facts(("course_sql", {"status": "archived"})))

    assert codes(errors) == [PlanErrorCode.OPPORTUNITY_UNAVAILABLE]


def test_step_without_an_opportunity_is_checked_only_for_its_deadline() -> None:
    own = step("course_sql", opportunity_id=None, deadline_on=date(2026, 12, 1))

    assert codes(check(own)) == [PlanErrorCode.DEADLINE_IN_PAST]


# --- requirements ---------------------------------------------------------------------------------------


def test_missing_skill_is_an_unmet_requirement() -> None:
    errors = check(step("tbank_test"))

    assert codes(errors) == [PlanErrorCode.UNMET_REQUIREMENT]
    assert errors[0].details == {"requirement": "skill", "skill_code": "python", "min_level": 2, "actual": 0}


def test_skill_is_met_by_the_person_level() -> None:
    assert check(step("tbank_test"), person=world.person(track="spo", grade=3, skills={"python": 2})) == []


def test_skill_is_met_by_an_earlier_step_that_gives_it() -> None:
    errors = check(step("course_python"), step("tbank_test", start=1), edges=(edge("course_python", "tbank_test"),))

    assert errors == []


def test_step_in_the_plan_without_an_edge_does_not_close_the_requirement() -> None:
    errors = check(step("course_python"), step("tbank_test", start=1))

    assert codes(errors) == [PlanErrorCode.UNMET_REQUIREMENT]


def test_failed_step_does_not_close_the_requirement() -> None:
    failed = step("course_python", status=StepStatus.FAILED)

    errors = check(failed, step("tbank_test", start=1), edges=(edge("course_python", "tbank_test"),))

    assert codes(errors) == [PlanErrorCode.UNMET_REQUIREMENT]


def test_stage_without_the_stage_before_it() -> None:
    person = world.person(track="spo", grade=3, skills={"sql": 1})

    errors = check(step("tbank_internship"), person=person)

    assert codes(errors) == [PlanErrorCode.UNMET_REQUIREMENT]
    assert errors[0].details == {"requirement": "next_stage", "opportunity_ids": [str(uid("tbank_test"))]}


def test_stage_is_open_after_the_stage_before_it_or_with_its_result() -> None:
    skilled = world.person(track="spo", grade=3, skills={"sql": 1, "python": 2})
    passed = world.person(
        track="spo", grade=3, skills={"sql": 1}, achievements=(world.achievement("tbank_test", "participant"),)
    )
    chain = (edge("tbank_test", "tbank_internship", EdgeReason.NEXT_STAGE),)

    assert check(step("tbank_test"), step("tbank_internship", start=1), edges=chain, person=skilled) == []
    assert check(step("tbank_internship"), person=passed) == []


def test_requirements_about_the_person() -> None:
    school = world.person(
        track="school", grade=10, skills={"sql": 1}, achievements=(world.achievement("tbank_test", "winner"),)
    )

    errors = check(step("tbank_internship"), person=school)

    assert [(e.code, e.details["requirement"]) for e in errors] == [(PlanErrorCode.UNMET_REQUIREMENT, "track")]
    assert errors[0].details == {"requirement": "track", "required": "spo", "actual": "school"}


def test_grade_requirement() -> None:
    first_year = world.person(
        track="spo", grade=1, skills={"sql": 1}, achievements=(world.achievement("tbank_test", "winner"),)
    )

    errors = check(step("tbank_internship"), person=first_year)

    assert [e.details for e in errors] == [{"requirement": "grade", "min": 2, "max": None, "actual": 1}]


def test_paid_step_for_a_person_who_wants_only_free_preparation() -> None:
    errors = check(step("course_informatics_paid"))

    assert [e.details for e in errors] == [{"requirement": "money", "amount": 15000}]
    assert check(step("course_informatics_paid"), person=world.person(paid_prep=True)) == []


def test_requirements_in_the_json_value() -> None:
    requirements = (
        world.requirement("region", value={"regions": ["Санкт-Петербург"]}),
        world.requirement("time", value={"hours_per_week": 12}),
        world.requirement("result", value={"subject": "math", "min_score": 80}),
        world.requirement("result", value={"opportunity_id": str(uid("meetup")), "condition": "participation"}),
    )
    special = world.opportunity_facts_of("special", "event", deadline=date(2027, 3, 1), requirements=requirements)
    person = world.person(scores=(world.exam_score("math", 70),))
    own = step("course_sql", key=uid("step.special"), opportunity_id=special.id, title="special")

    errors = check(own, person=person, catalog={**facts(), special.id: special})

    assert [e.details for e in errors] == [
        {"requirement": "region", "regions": ["Санкт-Петербург"], "actual": "Москва"},
        {"requirement": "time", "hours_per_week": 12, "actual": 10},
        {"requirement": "result", "subject": "math", "min_score": 80, "actual": 70},
        {"requirement": "result", "opportunity_id": str(uid("meetup")), "condition": "participation"},
    ]


def test_requirement_that_cannot_be_read_counts_as_unmet() -> None:
    special = world.opportunity_facts_of(
        "special", "event", deadline=date(2027, 3, 1), requirements=(world.requirement("grade", value={"from": "9"}),)
    )
    own = step("course_sql", key=uid("step.special"), opportunity_id=special.id, title="special")

    errors = check(own, catalog={special.id: special})

    assert [e.details for e in errors] == [{"requirement": "grade", "problem": "unreadable"}]


def test_score_the_person_does_not_have_yet_is_not_called_insufficient() -> None:
    special = world.opportunity_facts_of(
        "special", "event", deadline=date(2027, 3, 1),
        requirements=(world.requirement("result", value={"subject": "math", "min_score": 80}),),
    )  # fmt: skip
    own = step("course_sql", key=uid("step.special"), opportunity_id=special.id, title="special")

    assert check(own, catalog={special.id: special}) == []


# --- weeks and order -------------------------------------------------------------------------------------


def test_overloaded_week_names_the_week_the_steps_and_the_choices() -> None:
    errors = check(step("course_sql", hours_planned=8), step("meetup", hours_planned=5))

    assert codes(errors) == [PlanErrorCode.WEEK_OVERLOAD]
    assert errors[0].details == {
        "week_start": "2026-12-14",
        "hours": 13.0,
        "capacity": 10,
        "step_keys": [str(uid("step.course_sql")), str(uid("step.meetup"))],
        "options": ["remove_variant", "replace_step", "add_hours"],
    }


def test_hours_are_spread_evenly_over_the_weeks_of_a_step() -> None:
    long = step("course_sql", weeks=2, hours_planned=16)

    assert check(long, step("meetup", hours_planned=2)) == []
    assert codes(check(long, step("meetup", hours_planned=3))) == [PlanErrorCode.WEEK_OVERLOAD]


def test_every_overloaded_week_is_reported() -> None:
    errors = check(step("course_sql", weeks=3, hours_planned=36))

    assert [e.details["week_start"] for e in errors] == ["2026-12-14", "2026-12-21", "2026-12-28"]


def test_more_hours_remove_the_overload() -> None:
    assert check(step("course_sql", hours_planned=8), step("meetup", hours_planned=5), hours=13) == []


def test_finished_steps_and_past_weeks_do_not_load_the_week() -> None:
    done = step("course_sql", hours_planned=40, status=StepStatus.DONE)
    started = step("meetup", start=-3, weeks=4, hours_planned=40)

    assert check(done, started) == []


def test_step_must_end_before_the_step_that_depends_on_it_starts() -> None:
    person = world.person(track="spo", grade=3)
    same_week = (step("course_python"), step("tbank_test"))

    errors = check(*same_week, edges=(edge("course_python", "tbank_test"),), person=person)

    assert codes(errors) == [PlanErrorCode.WRONG_ORDER]
    assert errors[0].step_key == uid("step.tbank_test")
    assert errors[0].details == {"after_step": str(uid("step.course_python")), "reason": "requirement"}


def test_finished_step_may_be_anywhere_before() -> None:
    done = step("course_python", start=2, status=StepStatus.DONE)

    assert check(done, step("tbank_test"), edges=(edge("course_python", "tbank_test"),)) == []


def test_cycle_is_reported() -> None:
    errors = check(
        step("course_sql"),
        step("meetup", start=1),
        edges=(edge("course_sql", "meetup"), edge("meetup", "course_sql")),
    )

    assert PlanErrorCode.CYCLE in codes(errors)
    cycle = next(e for e in errors if e.code is PlanErrorCode.CYCLE)
    assert set(cycle.details["step_keys"]) == {str(uid("step.course_sql")), str(uid("step.meetup"))}


def test_work_planned_after_the_last_day_of_the_opportunity() -> None:
    errors = check(step("meetup", start=7))  # the meetup is on 30 January, the seventh week starts on 1 February

    assert codes(errors) == [PlanErrorCode.OUTSIDE_DATES]


def test_course_with_its_own_dates_cannot_start_earlier() -> None:
    person = world.person()
    early = step("course_algorithms", start=0, weeks=10)

    errors = check(early, person=person)

    assert codes(errors) == [PlanErrorCode.OUTSIDE_DATES]
    assert errors[0].details["starts_on"] == "2027-01-11"
