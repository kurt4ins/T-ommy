"""The agent reports every route it proposes to product analytics, before the check drops the ones that fail."""

import uuid
from collections.abc import Callable

from tests.agent.conftest import (
    BUILD_SCRIPT,
    Client,
    Neighbours,
    ScriptedModel,
    call,
    explain_routes,
    run_view,
    say,
    start,
)
from tests.conftest import RecordedAnalytics
from tests.planning.conftest import create_university_goal

type UseModel = Callable[..., ScriptedModel]


async def test_routes_proposed_by_the_agent_are_reported_with_the_verdict(
    client: Client, schoolgirl: uuid.UUID, use_model: UseModel, analytics_events: RecordedAnalytics
) -> None:
    await create_university_goal(client)
    use_model(*BUILD_SCRIPT, explain_routes)

    run = await run_view(client, await start(client))

    assert run["status"] == "succeeded", run
    checked = analytics_events.named("recommendation_validated")
    assert checked
    assert {(e["source"], e["trigger"], e["verdict"]) for e in checked} == {("agent", "build", "feasible")}


async def test_route_the_agent_had_to_repair_counts_as_one_infeasible_and_one_feasible(
    client: Client,
    schoolgirl: uuid.UUID,
    agent_world: Neighbours,
    use_model: UseModel,
    analytics_events: RecordedAnalytics,
) -> None:
    agent_world.profile.onboard(schoolgirl, hours=6)
    await create_university_goal(client)
    use_model(
        *BUILD_SCRIPT[:6],
        call("propose_strategies", strategies=["combined"]),
        call("propose_strategies", strategies=["exams"]),
        say("Оставил маршрут через экзамены."),
        *BUILD_SCRIPT[8:],
        explain_routes,
    )

    run = await run_view(client, await start(client))

    assert run["status"] == "succeeded", run
    checked = analytics_events.named("recommendation_validated")
    assert [(e["strategy"], e["verdict"], e["error_codes"]) for e in checked] == [
        ("combined", "infeasible", ["week_overload"]),
        ("exams", "feasible", []),
    ]
