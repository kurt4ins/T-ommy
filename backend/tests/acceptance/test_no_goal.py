"""Scenario 3. A person without a goal: the feed, reactions, a first route to try things out, then a goal
of their own choice and an ordinary route to it.

The step "goals suggested from the reactions" belongs to the agent and has its own test with a scripted
model: no model key is available to the tests. The rest of the scenario does not depend on the model.
"""

import uuid

import pytest
from litestar import Litestar
from litestar.testing import AsyncTestClient

from evaluation.checks import check_plan, step_from_api
from evaluation.dataset import GoalSpec
from evaluation.runner import read_opportunities, read_person
from evaluation.world import TODAY, CatalogIndex, Person
from tests.acceptance.conftest import make_person
from tests.agent.conftest import ScriptedModel, answer, call, calls, finished, say
from tnavigator.db import session_scope
from tnavigator.modules.agent import interface as agent
from tnavigator.modules.agent.infrastructure import tasks as agent_tasks

INTERNSHIP = "Стажировка в VK для студентов колледжей"
ANSWERS = {
    "track": "spo",
    "grade": 2,
    "region": "Челябинск",
    "hours_per_week": 6,
    "paid_prep": False,
    "paid_tuition": False,
    "format": "any",
}


async def react_in_the_feed(person: Person) -> tuple[list[str], str]:
    """The person looks through the feed, likes the first four cards and hides the fifth."""
    feed = await person.call("GET", "/api/catalog/feed")
    assert len(feed) >= 5
    assert all(card["audience_track"] in ("spo", "any", None) for card in feed), "the feed suits a college student"
    assert all(not card["price"] for card in feed), "and somebody who does not pay for courses"
    liked, disliked = feed[:4], feed[4]
    for card in liked:
        await person.call("PUT", f"/api/profile/reactions/{card['id']}", json={"reaction": "like"})
    await person.call("PUT", f"/api/profile/reactions/{disliked['id']}", json={"reaction": "dislike"})
    seen = {card["id"] for card in (*liked, disliked)}
    assert not seen & {card["id"] for card in await person.call("GET", "/api/catalog/feed")}
    return [card["title"] for card in liked], disliked["title"]


async def test_person_without_a_goal_gets_from_the_feed_to_an_ordinary_route(
    client: AsyncTestClient[Litestar], catalog_index: CatalogIndex
) -> None:
    person = make_person(client, catalog_index, id="acceptance-no-goal", answers=ANSWERS)

    # Onboarding without a goal: there is nothing to plan yet, and the service says so in words.
    await person.onboard()
    status, answer = await person.try_call("GET", "/api/planning/goal")
    assert (status, answer["code"]) == (404, "goal_not_found")

    # The feed and the reactions to it.
    _, disliked = await react_in_the_feed(person)

    # "I want to try things out": a short route of light steps, without what the person hid.
    await person.call("POST", "/api/planning/goal", json={"type": "exploration", "title": "Попробовать разное"})
    tryout = (await person.propose())["versions"]
    assert [route["strategy"] for route in tryout] == ["custom"]
    assert tryout[0]["steps"]
    assert disliked not in {step["title"] for step in tryout[0]["steps"]}
    assert tryout[0]["metrics"]["hours_per_week"] <= ANSWERS["hours_per_week"]

    # The person makes up their mind: the try-out goal is put aside and an ordinary goal takes its place.
    closed = await person.call("POST", "/api/planning/goal/close", json={"status": "archived"})
    assert closed["status"] == "archived"
    chosen = GoalSpec(type="internship", title="Стажировка в VK", opportunities=(INTERNSHIP,))
    goal = await person.call("POST", "/api/planning/goal", json=person.goal_body(chosen))
    assert [variant["opportunity_id"] for variant in goal["variants"]] == [str(catalog_index.opportunity(INTERNSHIP))]

    # An ordinary route to it: it ends with the internship, fits the person's hours and every step can be done.
    routes = (await person.propose())["versions"]
    assert routes, "a route to the chosen internship is offered"
    route = routes[0]
    assert route["strategy"] != "custom"
    assert INTERNSHIP in [step["title"] for step in route["steps"]]
    assert not route["metrics"]["uncovered"]
    verdicts = check_plan(
        [step_from_api(step) for step in route["steps"]],
        opportunities=await read_opportunities(),
        person=await read_person(person.user_id),
        today=TODAY,
    )
    assert [verdict for verdict in verdicts if not verdict.feasible] == []
    status, accepted = await person.accept(route, None)
    assert status == 200
    assert (await person.plan())["accepted"]["id"] == accepted["id"]


async def test_goals_are_suggested_from_the_reactions(
    client: AsyncTestClient[Litestar], catalog_index: CatalogIndex, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The agent's step of the scenario. The agent, its tools and the planner are real; the model is scripted."""
    person = make_person(client, catalog_index, id="acceptance-suggestions", answers=ANSWERS)
    await person.onboard()
    await react_in_the_feed(person)
    internship = {"type": "internship", "opportunity_id": str(catalog_index.opportunity(INTERNSHIP))}
    model = ScriptedModel(
        calls("get_profile"),
        say("Нравятся курсы по разработке."),
        say("В каталоге есть стажировка в VK для студентов колледжей."),
        call("estimate_goal", **internship),
        say("Путь к стажировке в VK выполним."),
        answer(goals=[{**internship, "title": "Стажировка в VK", "why": "Тебе понравились курсы по разработке"}]),
    )
    monkeypatch.setattr(agent_tasks, "build_model", lambda: model)

    run = await person.call("POST", "/api/agent/runs", json={"trigger": "suggest_goals"})
    await finished(run["id"])

    found = await person.call("GET", "/api/agent/goal-suggestions")
    (suggested,) = found["suggested_goals"]
    assert (suggested["title"], suggested["opportunity_id"]) == ("Стажировка в VK", internship["opportunity_id"])
    assert 0 < suggested["hours_per_week"] <= ANSWERS["hours_per_week"], "the price is counted by the planner"
    assert INTERNSHIP in suggested["key_steps"]
    status, _ = await person.try_call("GET", "/api/planning/goal")
    assert status == 404, "a suggestion stores nothing: the choice is the person's"


async def test_without_a_model_key_the_suggestion_run_fails_honestly(
    client: AsyncTestClient[Litestar], catalog_index: CatalogIndex
) -> None:
    person = make_person(client, catalog_index, id="acceptance-no-model", answers=ANSWERS)
    await person.onboard()
    await react_in_the_feed(person)

    run = await person.call("POST", "/api/agent/runs", json={"trigger": "suggest_goals"})
    await finished(run["id"])

    async with session_scope() as session:
        closed = await agent.get_run(session, uuid.UUID(run["id"]))
    assert closed is not None
    assert (closed.status, closed.error) == ("failed", "model_unavailable")
    assert (await person.call("GET", "/api/agent/goal-suggestions"))["suggested_goals"] == []
