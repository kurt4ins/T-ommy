"""Scenario 3. A person without a goal: the feed, reactions, a first route to try things out, then a goal
of their own choice and an ordinary route to it.

The step "goals suggested from the reactions" belongs to the agent. The agent module is a stub in
this branch, so that step has its own test, which is skipped until the agent can be started. The rest
of the scenario does not depend on it: the person picks the goal themselves.
"""

import pytest
from litestar import Litestar
from litestar.testing import AsyncTestClient

from evaluation.checks import check_plan, step_from_api
from evaluation.dataset import GoalSpec
from evaluation.runner import read_opportunities, read_person
from evaluation.world import TODAY, CatalogIndex, Person
from tests.acceptance.conftest import make_person
from tnavigator.db import session_scope
from tnavigator.modules.agent import interface as agent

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
    """The person looks through the feed, likes the first two cards and hides the third."""
    feed = await person.call("GET", "/api/catalog/feed")
    assert len(feed) >= 3
    assert all(card["audience_track"] in ("spo", "any", None) for card in feed), "the feed suits a college student"
    assert all(not card["price"] for card in feed), "and somebody who does not pay for courses"
    liked, disliked = feed[:2], feed[2]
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
    client: AsyncTestClient[Litestar], catalog_index: CatalogIndex
) -> None:
    person = make_person(client, catalog_index, id="acceptance-suggestions", answers=ANSWERS)
    await person.onboard()
    await react_in_the_feed(person)

    try:
        async with session_scope() as session:
            run_id = await agent.start_run(session, user_id=person.user_id, trigger=agent.RunTrigger.SUGGEST_GOALS)
    except NotImplementedError:
        pytest.skip("Goals are suggested by the agent, and the agent module is still a stub in this branch")

    async with session_scope() as session:
        run = await agent.get_run(session, run_id)
    assert run is not None
    assert run.trigger is agent.RunTrigger.SUGGEST_GOALS
