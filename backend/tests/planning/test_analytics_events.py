"""What planning tells product analytics: checked routes, the chosen strategy and the person's marks on steps."""

import uuid
from typing import Any

from tests.conftest import RecordedAnalytics
from tests.planning.conftest import Client, Neighbours, accept, by_title, create_university_goal, propose


async def mark(client: Client, step: dict[str, Any], status: str, **body: Any) -> None:
    response = await client.post(f"/api/planning/steps/{step['id']}/status", json={"status": status, **body})
    assert response.status_code == 200, response.text


async def test_every_route_made_by_the_catalog_rules_is_reported_with_the_verdict_of_the_check(
    client: Client, schoolgirl: uuid.UUID, analytics_events: RecordedAnalytics
) -> None:
    await create_university_goal(client)

    await propose(client)

    checked = analytics_events.named("recommendation_validated")
    assert [(e["source"], e["strategy"], e["verdict"], e["feasible"]) for e in checked] == [
        ("catalog", "exams", "feasible", True),
        ("catalog", "olympiads", "feasible", True),
        ("catalog", "combined", "feasible", True),
    ]
    assert checked[0]["steps_count"] == 3
    assert checked[0]["error_codes"] == []
    assert {distinct_id for _, distinct_id, _ in analytics_events.sent} == {str(schoolgirl)}


async def test_route_that_does_not_pass_is_counted_as_infeasible_before_it_is_dropped(
    client: Client, schoolgirl: uuid.UUID, neighbours: Neighbours, analytics_events: RecordedAnalytics
) -> None:
    neighbours.profile.onboard(schoolgirl, hours=6)
    await create_university_goal(client)

    proposals = await propose(client, strategies=["combined"])

    assert proposals["versions"] == []
    (checked,) = analytics_events.named("recommendation_validated")
    assert (checked["verdict"], checked["feasible"], checked["error_codes"]) == ("infeasible", False, ["week_overload"])


async def test_route_on_last_years_rules_is_feasible_and_says_so(
    client: Client, schoolgirl: uuid.UUID, analytics_events: RecordedAnalytics
) -> None:
    await create_university_goal(client, "hse_se")

    await propose(client, strategies=["exams"])

    (checked,) = analytics_events.named("recommendation_validated")
    assert (checked["verdict"], checked["relies_on_unconfirmed"], checked["unconfirmed_facts_count"]) == (
        "feasible", True, 1,
    )  # fmt: skip


async def test_choosing_a_route_is_reported_once(
    client: Client, schoolgirl: uuid.UUID, analytics_events: RecordedAnalytics
) -> None:
    await create_university_goal(client)
    olympiads = (await propose(client, strategies=["olympiads"]))["versions"][0]

    await accept(client, olympiads)
    await accept(client, olympiads)  # a second tap changes nothing

    assert analytics_events.named("strategy_selected") == [
        {
            "strategy": "olympiads",
            "version_number": 1,
            "first_plan": True,
            "by_agent": False,
            "feasibility": "conditional",
        }
    ]


async def test_starting_or_finishing_a_step_counts_as_action_once(
    client: Client, schoolgirl: uuid.UUID, analytics_events: RecordedAnalytics
) -> None:
    await create_university_goal(client)
    steps = by_title(await accept(client, (await propose(client, strategies=["olympiads"]))["versions"][0]))

    await mark(client, steps["course_algorithms"], "in_progress")
    await mark(client, steps["course_algorithms"], "done", result="participant")
    await mark(client, steps["course_algorithms"], "done", result="participant")  # a second tap
    await mark(client, steps["olymp_vp_qualifying"], "done")

    assert analytics_events.named("action_started") == [
        {"kind": "step_in_progress", "step_kind": "course"},
        {"kind": "step_done", "step_kind": "olympiad"},
    ]
    assert [(e["previous_status"], e["status"]) for e in analytics_events.named("step_marked")] == [
        ("planned", "in_progress"),
        ("in_progress", "done"),
        ("planned", "done"),
    ]


async def test_step_that_did_not_work_out_is_reported_but_is_not_an_action(
    client: Client, schoolgirl: uuid.UUID, analytics_events: RecordedAnalytics
) -> None:
    await create_university_goal(client)
    steps = by_title(await accept(client, (await propose(client, strategies=["olympiads"]))["versions"][0]))

    await mark(client, steps["olymp_vp_qualifying"], "failed")

    assert analytics_events.named("action_started") == []
    assert [e["status"] for e in analytics_events.named("step_marked")] == ["failed"]


async def test_refused_request_sends_nothing(
    client: Client, schoolgirl: uuid.UUID, analytics_events: RecordedAnalytics
) -> None:
    await create_university_goal(client)
    steps = by_title(await accept(client, (await propose(client, strategies=["olympiads"]))["versions"][0]))
    await mark(client, steps["course_algorithms"], "done")
    sent = len(analytics_events.sent)

    response = await client.post(
        f"/api/planning/steps/{steps['course_algorithms']['id']}/status", json={"status": "planned"}
    )

    assert response.status_code == 409
    assert len(analytics_events.sent) == sent
