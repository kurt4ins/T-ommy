"""Versions of a plan: the rebuild after an event, what changed, and the metrics."""

from dataclasses import replace
from datetime import date
from typing import Any

from tests.planning import world
from tests.planning.world import TODAY, uid
from tnavigator.modules.planning.domain.builder import BuildRequest, ExistingStep, PlanDraft, build_plan
from tnavigator.modules.planning.domain.facts import OpportunityFacts
from tnavigator.modules.planning.domain.graph import GraphStep, PlanGraph
from tnavigator.modules.planning.domain.validation import validate_plan
from tnavigator.modules.planning.domain.values import GoalType, StepStatus, Strategy
from tnavigator.modules.planning.domain.versions import (
    ReplanEvent,
    affected_steps,
    compute_metrics,
    diff_graphs,
    is_pure_reschedule,
    is_unchanged,
    replan,
)

STUDENT = world.person(track="spo", grade=3, hours=10)
INTERNSHIPS = ("tbank_internship", "yandex_internship")
FOUR = ("itmo_se", "itmo_ai", "hse_se", "mipt_ami")


def internship_request(**changes: Any) -> BuildRequest:
    request = BuildRequest(
        goal_type=GoalType.INTERNSHIP,
        strategy=Strategy.COMBINED,
        variants=world.variants(*INTERNSHIPS),
        person=STUDENT,
        candidates=world.catalog_facts(),
        today=TODAY,
    )
    return replace(request, **changes)


def university_request(strategy: Strategy = Strategy.COMBINED, **changes: Any) -> BuildRequest:
    request = BuildRequest(
        goal_type=GoalType.UNIVERSITY,
        strategy=strategy,
        variants=world.variants(*FOUR),
        person=world.person(hours=14),
        candidates=world.catalog_facts(),
        today=TODAY,
        admission_year=world.ADMISSION_YEAR,
    )
    return replace(request, **changes)


def accepted(draft: PlanDraft, statuses: dict[str, StepStatus] | None = None) -> PlanGraph:
    """The draft as a stored version: every new step gets its own id, some steps have moved on."""
    stored = draft.graph.rekeyed({key: uid(f"step.{key}") for key in draft.new_keys})
    by_title = statuses or {}
    return replace(stored, steps=tuple(replace(s, status=by_title.get(s.title, s.status)) for s in stored.steps))


def as_existing(graph: PlanGraph, results: dict[str, str] | None = None) -> tuple[ExistingStep, ...]:
    return tuple(
        ExistingStep(
            id=s.key,
            opportunity_id=s.opportunity_id,
            status=s.status,
            result=(results or {}).get(s.title),
            slot=(s.week_start, s.week_end),
            hours_planned=s.hours_planned,
        )
        for s in graph.steps
    )


def moved(candidates: tuple[OpportunityFacts, ...], name: str, **changes: Any) -> tuple[OpportunityFacts, ...]:
    return tuple(replace(o, **changes) if o.title == name else o for o in candidates)


def titles(graph: PlanGraph) -> dict[str, GraphStep]:
    return {s.title: s for s in graph.steps}


def weeks(graph: PlanGraph) -> dict[str, tuple[date, date]]:
    return {s.title: (s.week_start, s.week_end) for s in graph.steps}


def rebuild(
    request: BuildRequest, current: PlanGraph, event: ReplanEvent, results: dict[str, str] | None = None
) -> tuple[PlanDraft, dict[str, Any]]:
    draft = replan(replace(request, existing=as_existing(current, results)), current, event)
    return draft, diff_graphs(current, draft.graph, not_needed=draft.not_needed)


# --- rebuild ---------------------------------------------------------------------------------------


def test_event_that_changes_nothing_gives_the_same_plan() -> None:
    request = internship_request()
    current = accepted(build_plan(request))

    draft, diff = rebuild(request, current, ReplanEvent("rule_changed", opportunity_id=uid("olymp_itmo")))

    assert draft.graph == current
    assert is_unchanged(diff)
    assert not draft.new_keys


def test_moved_deadline_touches_only_that_step_and_what_follows_it() -> None:
    request = internship_request()
    current = accepted(build_plan(request))
    # The test moves a month earlier; python course before it and the other branch do not depend on it.
    changed = moved(request.candidates, "tbank_test", deadline_on=date(2027, 3, 1))
    event = ReplanEvent("deadline_moved", opportunity_id=uid("tbank_test"))

    draft, diff = rebuild(replace(request, candidates=changed), current, event)

    assert affected_steps(current, event, request=request) == {
        uid("step." + str(uid(n))) for n in ("tbank_test", "tbank_internship")
    }
    assert [m["title"] for m in diff["moved"]] == ["tbank_test"]
    assert diff["moved"][0]["from"]["deadline_on"] == "2027-04-01"
    assert diff["moved"][0]["to"]["deadline_on"] == "2027-03-01"
    assert is_pure_reschedule(diff)
    before, after = weeks(current), weeks(draft.graph)
    assert {t for t in before if before[t] != after[t]} == set()  # the weeks themselves still fit
    assert len(diff["kept"]) == 4


def test_moved_deadline_reschedules_the_step_when_its_weeks_no_longer_fit() -> None:
    request = internship_request()
    current = accepted(build_plan(request))
    course_end = weeks(current)["course_python"][1]
    changed = moved(request.candidates, "course_sql", deadline_on=date(2026, 12, 27))

    draft, diff = rebuild(
        replace(request, candidates=changed), current, ReplanEvent("deadline_moved", opportunity_id=uid("course_sql"))
    )

    before, after = weeks(current), weeks(draft.graph)
    assert after["course_sql"][1] <= date(2026, 12, 21)
    assert before["course_sql"][0] > course_end  # it used to come after the python course
    assert after["course_python"] == before["course_python"]  # which stays where it was
    assert after["yandex_internship"] == before["yandex_internship"]
    assert [m["title"] for m in diff["moved"]] == ["course_sql"]


def test_event_is_recognised_by_the_changed_date_even_without_naming_the_opportunity() -> None:
    request = internship_request()
    current = accepted(build_plan(request))
    changed = moved(request.candidates, "tbank_test", deadline_on=date(2027, 3, 1))

    _, diff = rebuild(replace(request, candidates=changed), current, ReplanEvent("deadline_moved"))

    assert [m["title"] for m in diff["moved"]] == ["tbank_test"]


def test_failed_selection_keeps_the_progress_and_drops_only_the_closed_branch() -> None:
    """The second acceptance scenario: "did not pass the selection" through the bot."""
    request = internship_request()
    current = accepted(
        build_plan(request),
        {"course_python": StepStatus.DONE, "course_sql": StepStatus.IN_PROGRESS, "tbank_test": StepStatus.FAILED},
    )
    event = ReplanEvent("step_result", step_id=titles(current)["tbank_test"].key, payload={"status": "failed"})

    draft, diff = rebuild(request, current, event)

    after = titles(draft.graph)
    assert set(after) == {"course_python", "yandex_internship"}
    assert after["course_python"].status is StepStatus.DONE
    assert weeks(draft.graph)["course_python"] == weeks(current)["course_python"]
    assert {r["title"] for r in diff["removed"]} == {"tbank_test", "tbank_internship", "course_sql"}
    # The sql course was needed only for the closed internship: the person decides what to do with it.
    assert draft.not_needed == (titles(current)["course_sql"].key,)
    assert diff["not_needed"] == [str(titles(current)["course_sql"].key)]
    assert diff["preserved_done"] == [str(after["course_python"].key)]
    assert [n.variant_id for n in draft.uncovered] == [uid("variant.tbank_internship")]


def test_step_in_progress_stays_when_it_still_leads_to_a_variant() -> None:
    request = internship_request()
    current = accepted(build_plan(request), {"course_python": StepStatus.IN_PROGRESS, "tbank_test": StepStatus.FAILED})
    event = ReplanEvent("step_result", step_id=titles(current)["tbank_test"].key)

    draft, _ = rebuild(request, current, event)

    assert titles(draft.graph)["course_python"].status is StepStatus.IN_PROGRESS
    assert weeks(draft.graph)["course_python"] == weeks(current)["course_python"]
    assert not draft.not_needed


def test_done_steps_are_never_removed_by_a_rebuild() -> None:
    request = university_request()
    done = {"course_math": StepStatus.DONE, "olymp_vp_qualifying": StepStatus.DONE}
    current = accepted(build_plan(request), done)
    results = {"olymp_vp_qualifying": "prize_winner"}

    for event in (
        ReplanEvent("time_changed", payload={"hours_per_week": 6}),
        ReplanEvent("rule_changed", program_id=uid("hse_se")),
        ReplanEvent("deadline_missed", step_id=titles(current)["olymp_itmo"].key),
    ):
        draft, diff = rebuild(request, current, event, results)

        assert {t for t, s in titles(draft.graph).items() if s.status is StepStatus.DONE} == set(done)
        assert weeks(draft.graph)["course_math"] == weeks(current)["course_math"]
        assert not [r for r in diff["removed"] if r["status"] == "done"]


def test_less_time_reschedules_all_future_steps_into_the_new_hours() -> None:
    request = university_request(Strategy.EXAMS)
    current = accepted(build_plan(request))

    draft, diff = rebuild(request, current, ReplanEvent("time_changed", payload={"hours_per_week": 7}))

    assert draft.hours_per_week == 7
    assert max(draft.graph.week_loads(since=TODAY).values()) <= 7
    assert {m["title"] for m in diff["moved"]} == set(titles(current))
    assert is_pure_reschedule(diff)


def test_removed_variant_takes_away_the_steps_that_served_only_it() -> None:
    request = university_request(Strategy.OLYMPIADS)
    current = accepted(build_plan(request))
    without_itmo_ai = replace(request, variants=tuple(v for v in request.variants if v.id != uid("variant.itmo_ai")))

    draft, diff = rebuild(without_itmo_ai, current, ReplanEvent("goal_changed"))

    assert [r["title"] for r in diff["removed"]] == ["olymp_itmo"]
    assert not diff["added"]
    kept = titles(draft.graph)
    assert kept["volunteer_points"].serves_variants_count == 3
    assert weeks(draft.graph)["olymp_vp_final"] == weeks(current)["olymp_vp_final"]


def test_added_variant_adds_steps_around_the_ones_already_planned() -> None:
    small = university_request(Strategy.OLYMPIADS, variants=world.variants("hse_se"))
    current = accepted(build_plan(small))
    bigger = replace(small, variants=world.variants("hse_se", "itmo_ai"))

    draft, diff = rebuild(bigger, current, ReplanEvent("goal_changed"))

    assert [a["title"] for a in diff["added"]] == ["olymp_itmo"]
    assert draft.new_keys == {uid("olymp_itmo")}
    assert not diff["moved"]
    assert (
        validate_plan(
            draft.graph,
            opportunities={o.id: o for o in bigger.candidates},
            person=bigger.person,
            today=TODAY,
            hours_per_week=14,
        )
        == []
    )


def test_changed_rules_of_a_program_recalculate_only_the_steps_that_serve_it() -> None:
    request = university_request(Strategy.OLYMPIADS)
    current = accepted(build_plan(request))
    event = ReplanEvent("rule_changed", program_id=uid("itmo_ai"))

    affected = affected_steps(current, event, request=request)

    by_key = {s.key: s.title for s in current.steps}
    assert {by_key[k] for k in affected} == {"olymp_itmo", "volunteer_points"}


def test_withdrawn_benefit_replaces_the_olympiad_with_what_is_left() -> None:
    """The first acceptance scenario: a university changed its admission rules."""
    request = university_request(Strategy.OLYMPIADS, variants=world.variants("itmo_ai", "hse_se"))
    current = accepted(build_plan(request), {"course_algorithms": StepStatus.DONE})
    no_benefit = moved(request.candidates, "olymp_itmo", outcomes=())
    event = ReplanEvent("rule_changed", opportunity_id=uid("olymp_itmo"), program_id=uid("itmo_ai"))

    draft, diff = rebuild(replace(request, candidates=no_benefit), current, event)

    assert [r["title"] for r in diff["removed"]] == ["olymp_itmo"]
    assert [a["title"] for a in diff["added"]] == ["volunteer_points"]
    assert weeks(draft.graph)["olymp_vp_final"] == weeks(current)["olymp_vp_final"]
    assert titles(draft.graph)["course_algorithms"].status is StepStatus.DONE
    assert not is_pure_reschedule(diff)
    assert not is_unchanged(diff)


def test_missed_deadline_drops_the_step_and_keeps_the_rest_in_place() -> None:
    request = university_request(Strategy.OLYMPIADS)
    finished = {"course_algorithms": StepStatus.DONE, "olymp_vp_qualifying": StepStatus.DONE}
    current = accepted(build_plan(request), finished)
    later = date(2027, 3, 1)  # the day after the deadline of olymp_itmo
    event = ReplanEvent("deadline_missed", step_id=titles(current)["olymp_itmo"].key)

    draft, diff = rebuild(replace(request, today=later), current, event, {"olymp_vp_qualifying": "prize_winner"})

    assert "olymp_itmo" not in titles(draft.graph)
    assert [r["title"] for r in diff["removed"]] == ["olymp_itmo"]
    assert weeks(draft.graph)["olymp_vp_final"] == weeks(current)["olymp_vp_final"]
    assert [n.variant_id for n in draft.uncovered] == []  # the extra points still cover itmo_ai


# --- diff ---------------------------------------------------------------------------------------------


def test_first_version_has_everything_added() -> None:
    graph = accepted(build_plan(internship_request()))

    diff = diff_graphs(None, graph)

    assert len(diff["added"]) == 5
    assert diff["removed"] == diff["moved"] == diff["kept"] == []


def test_diff_is_plain_json() -> None:
    request = internship_request()
    current = accepted(build_plan(request))
    changed = moved(request.candidates, "tbank_test", deadline_on=date(2027, 3, 1))

    _, diff = rebuild(replace(request, candidates=changed), current, ReplanEvent("deadline_moved"))

    assert diff["moved"] == [
        {
            "step_id": str(titles(current)["tbank_test"].key),
            "title": "tbank_test",
            "from": {
                "week_start": "2027-01-25",
                "week_end": "2027-01-25",
                "deadline_on": "2027-04-01",
                "hours_planned": 8,
            },
            "to": {
                "week_start": "2027-01-25",
                "week_end": "2027-01-25",
                "deadline_on": "2027-03-01",
                "hours_planned": 8,
            },
        }
    ]


# --- metrics ----------------------------------------------------------------------------------------------


def metrics_of(request: BuildRequest, previous: PlanGraph | None = None) -> dict[str, Any]:
    draft = build_plan(request)
    graph = accepted(draft)
    return compute_metrics(
        draft, graph, opportunities={o.id: o for o in request.candidates}, today=TODAY, previous=previous
    )


def test_metrics_for_comparing_strategies() -> None:
    metrics = metrics_of(internship_request())

    assert metrics["hours_per_week"] == {"capacity": 10, "max": 10.0, "average": 9.1}
    assert metrics["total_hours"] == 64
    assert metrics["money"] == 0
    assert (metrics["steps_total"], metrics["shared_steps"], metrics["shared_step_share"]) == (5, 1, 0.2)
    assert [d["title"] for d in metrics["nearest_deadlines"]] == ["course_python", "course_sql", "tbank_test"]
    assert metrics["nearest_deadlines"][0]["deadline_on"] == "2027-03-01"
    assert metrics["unconfirmed_facts"] == []
    assert "preserved_progress" not in metrics


def test_metrics_count_money_of_the_steps_still_to_do() -> None:
    request = university_request(
        Strategy.EXAMS,
        person=world.person(hours=14, paid_prep=True),
        excluded=frozenset({uid("course_informatics")}),
    )

    assert metrics_of(request)["money"] == 15_000


def test_metrics_carry_the_facts_that_wait_for_confirmation_and_the_uncovered_needs() -> None:
    request = university_request(Strategy.EXAMS, variants=world.variants("hse_se"))
    request = replace(request, candidates=tuple(o for o in request.candidates if o.title != "course_russian"))

    metrics = metrics_of(request)

    assert metrics["unconfirmed_facts"] == [
        {
            "kind": "admission_rules",
            "ref_id": str(uid("hse_se")),
            "title": "hse_se",
            "detail": "Условия 2028 года пока не подтверждены, расчёт по правилам 2026 года",
        }
    ]
    assert metrics["uncovered"] == [
        {"kind": "exam_subject", "variant_id": str(uid("variant.hse_se")), "subject": "russian"}
    ]


def test_metrics_show_how_much_progress_a_rebuild_preserves() -> None:
    request = internship_request()
    current = accepted(
        build_plan(request),
        {"course_python": StepStatus.DONE, "course_sql": StepStatus.IN_PROGRESS, "tbank_test": StepStatus.FAILED},
    )
    draft = replan(replace(request, existing=as_existing(current)), current, ReplanEvent("step_result"))

    metrics = compute_metrics(
        draft, draft.graph, opportunities={o.id: o for o in request.candidates}, today=TODAY, previous=current
    )

    assert metrics["preserved_progress"] == {
        "done_before": 1,
        "done_kept": 1,
        "share": 1.0,
        "in_progress_before": 1,
        "in_progress_kept": 0,
    }
