"""Goals for a person without one: suggested from reactions in the feed, with the price counted by the planner."""

import uuid
from collections.abc import Callable
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from tests.agent.conftest import (
    Client,
    Conversation,
    Neighbours,
    ScriptedModel,
    answer,
    call,
    calls,
    run_view,
    say,
    start,
    steps_of,
)
from tests.planning.world import uid
from tnavigator.modules.agent.application.ports import ModelReply
from tnavigator.modules.catalog import interface as catalog
from tnavigator.modules.planning.infrastructure.models import GoalModel, PlanVersionModel
from tnavigator.modules.profile import interface as profile

type UseModel = Callable[..., ScriptedModel]

LIKED = ("olymp_itmo", "olymp_vp_qualifying", "course_algorithms", "course_informatics")
ITMO = {"type": "university", "program_ids": [str(uid("itmo_se")), str(uid("itmo_ai"))]}
HSE = {"type": "university", "program_ids": [str(uid("hse_se"))]}


def react(world: Neighbours, liked: tuple[str, ...] = LIKED, disliked: tuple[str, ...] = ("meetup",)) -> None:
    world.profile.reactions = {uid(name): profile.Reaction.LIKE for name in liked} | {
        uid(name): profile.Reaction.DISLIKE for name in disliked
    }


def script(*goals: dict[str, Any], estimate: dict[str, Any] = ITMO) -> tuple[Any, ...]:
    return (
        calls("get_profile"),
        say("Нравятся олимпиады по информатике и курсы по алгоритмам."),
        call("search_programs", text="itmo"),
        say("Есть программы ИТМО и ВШЭ."),
        call("estimate_goal", **estimate),
        say("Путь в ИТМО выполним."),
        answer(goals=list(goals)),
    )


async def suggestions(client: Client) -> dict[str, Any]:
    found: dict[str, Any] = (await client.get("/api/agent/goal-suggestions")).json()
    return found


async def test_goals_are_suggested_with_the_price_of_the_way_counted_by_the_planner(
    client: Client, schoolgirl: uuid.UUID, agent_world: Neighbours, use_model: UseModel, db_session: AsyncSession
) -> None:
    react(agent_world)
    use_model(
        *script(
            {**ITMO, "title": "Поступить в ИТМО на разработку", "why": "Тебе понравились олимпиада ИТМО и алгоритмы"},
            {**HSE, "title": "Поступить в ВШЭ на программную инженерию", "why": "Тебе интересна «Высшая проба»"},
        )
    )

    run = await run_view(client, await start(client, "suggest_goals"))

    assert (run["status"], run["completed_stages"]) == ("succeeded", ["understand", "search", "check", "explain"])
    found = await suggestions(client)
    assert found["reactions_needed"] == 0
    assert found["run"]["id"] == run["id"]
    itmo, hse = found["suggested_goals"]
    assert itmo == {
        "id": f"{run['id']}:1",
        "type": "university",
        "title": "Поступить в ИТМО на разработку",
        "why": "Тебе понравились олимпиада ИТМО и алгоритмы",
        "duration": "До поступления летом 2028 года",
        "hours_per_week": itmo["hours_per_week"],
        "total_hours": itmo["total_hours"],
        "steps_with_unknown_hours": 0,
        "key_steps": itmo["key_steps"],
        "program_ids": ITMO["program_ids"],
        "opportunity_id": None,
    }
    # The numbers are the planner's for this person: within her 14 hours a week, out of real steps.
    assert 0 < itmo["hours_per_week"] <= 14
    assert itmo["total_hours"] > 0
    assert set(itmo["key_steps"]) <= {o.title for o in agent_world.catalog.opportunities.values()}
    assert (hse["title"], hse["program_ids"]) == ("Поступить в ВШЭ на программную инженерию", HSE["program_ids"])
    # Counting the price stores nothing: the person still has no goal and no plan.
    assert list(await db_session.scalars(select(GoalModel))) == []
    assert list(await db_session.scalars(select(PlanVersionModel))) == []
    assert (await client.get("/api/planning/goal")).status_code == 404


async def test_estimate_tool_gives_the_model_the_same_numbers(
    client: Client, schoolgirl: uuid.UUID, agent_world: Neighbours, use_model: UseModel, db_session: AsyncSession
) -> None:
    react(agent_world)
    use_model(*script({**ITMO, "title": "Поступить в ИТМО", "why": "Нравятся олимпиады"}))

    run_id = await start(client, "suggest_goals")
    await run_view(client, run_id)

    estimated = next(r.output for r in await steps_of(db_session, run_id) if r.tool == "estimate_goal")
    assert estimated is not None
    goal = (await suggestions(client))["suggested_goals"][0]
    assert estimated["feasible"] is True
    assert (estimated["hours_per_week"], estimated["total_hours"], estimated["key_steps"]) == (
        goal["hours_per_week"],
        goal["total_hours"],
        goal["key_steps"],
    )
    assert estimated["admission_year"] == 2028


async def test_internship_is_suggested_to_a_college_student(
    client: Client, student: uuid.UUID, agent_world: Neighbours, use_model: UseModel
) -> None:
    react(agent_world, liked=("course_python", "course_sql", "tbank_internship", "tbank_test"))
    internship = {"type": "internship", "opportunity_id": str(uid("tbank_internship"))}
    use_model(
        *script(
            {**internship, "title": "Стажировка в Т-Банке", "why": "Ты отметил отбор и курс по Python"},
            estimate=internship,
        )
    )

    run = await run_view(client, await start(client, "suggest_goals"))

    assert run["status"] == "succeeded", run
    (goal,) = (await suggestions(client))["suggested_goals"]
    assert (goal["type"], goal["opportunity_id"], goal["program_ids"]) == (
        "internship",
        internship["opportunity_id"],
        [],
    )
    assert goal["duration"].startswith("До ")
    assert "course_python" in goal["key_steps"]


async def test_goal_that_is_not_in_the_catalog_or_cannot_be_reached_is_not_offered(
    client: Client, schoolgirl: uuid.UUID, agent_world: Neighbours, use_model: UseModel
) -> None:
    react(agent_world)
    agent_world.profile.onboard(schoolgirl, hours=1)
    use_model(
        *script(
            {"type": "university", "program_ids": [str(uuid.uuid4())], "title": "Поступить в Хогвартс", "why": "Магия"},
            {"type": "university", "program_ids": ["не идентификатор"], "title": "Куда-нибудь", "why": "Просто так"},
            {"type": "exploration", "title": "Просто попробовать", "why": "Не знаю"},
            # In the catalog, but the route does not fit into one hour a week.
            {**ITMO, "title": "Поступить в ИТМО", "why": "Нравятся олимпиады"},
        )
    )

    run = await run_view(client, await start(client, "suggest_goals"))

    assert (run["status"], run["error"]) == ("failed", "no_suggestions")
    assert run["message"] == (
        "Пока не получилось подобрать цели по твоим отметкам. Отметь ещё несколько возможностей в ленте"
    )
    assert (await suggestions(client))["suggested_goals"] == []


async def test_no_more_than_three_goals_are_offered(
    client: Client, schoolgirl: uuid.UUID, agent_world: Neighbours, use_model: UseModel
) -> None:
    react(agent_world)
    programs = ("itmo_se", "itmo_ai", "hse_se", "mipt_ami")
    use_model(
        *script(
            *(
                {
                    "type": "university",
                    "program_ids": [str(uid(name))],
                    "title": f"Поступить на {name}",
                    "why": "Подходит",
                }
                for name in programs
            )
        )
    )

    await run_view(client, await start(client, "suggest_goals"))

    assert [g["title"] for g in (await suggestions(client))["suggested_goals"]] == [
        "Поступить на itmo_se",
        "Поступить на itmo_ai",
        "Поступить на hse_se",
    ]


async def test_words_with_made_up_numbers_are_dropped_and_the_goal_keeps_its_catalog_name(
    client: Client, schoolgirl: uuid.UUID, agent_world: Neighbours, use_model: UseModel
) -> None:
    react(agent_world)
    made_up = {**HSE, "title": "Поступить в ВШЭ", "why": "Туда берут с 250 баллами, это легко"}

    def again(_: Conversation) -> ModelReply:
        return answer(goals=[made_up])

    use_model(*script(made_up), again)

    run = await run_view(client, await start(client, "suggest_goals"))

    assert run["status"] == "succeeded"
    (goal,) = (await suggestions(client))["suggested_goals"]
    assert (goal["title"], goal["why"]) == ("Поступить: HSE, hse_se", None)
    assert goal["hours_per_week"] > 0


async def test_goals_are_not_suggested_before_enough_reactions(
    client: Client, schoolgirl: uuid.UUID, agent_world: Neighbours
) -> None:
    react(agent_world, liked=("olymp_itmo", "course_algorithms"), disliked=())

    refused = await client.post("/api/agent/runs", json={"trigger": "suggest_goals"})

    assert (refused.status_code, refused.json()["code"]) == (422, "not_enough_reactions")
    assert refused.json()["detail"] == "Отметь ещё 3 в ленте, и я предложу цели"
    assert await suggestions(client) == {"suggested_goals": [], "reactions_needed": 3, "run": None}


async def test_exploration_goal_stays_in_place_while_other_goals_are_priced(
    client: Client, schoolgirl: uuid.UUID, agent_world: Neighbours, use_model: UseModel, db_session: AsyncSession
) -> None:
    react(agent_world)
    created = await client.post("/api/planning/goal", json={"type": "exploration", "title": "Пробую разное"})
    assert created.status_code == 201, created.text
    use_model(*script({**ITMO, "title": "Поступить в ИТМО", "why": "Нравятся олимпиады"}))

    run = await run_view(client, await start(client, "suggest_goals"))

    assert run["status"] == "succeeded", run
    assert len((await suggestions(client))["suggested_goals"]) == 1
    goals = list(await db_session.scalars(select(GoalModel)))
    assert [(g.type, g.status, g.title) for g in goals] == [("exploration", "active", "Пробую разное")]


# --- a thin catalog: fewer cards in the feed than the setting asks for --------------------------------

FOUR_CARDS = ("olymp_itmo", "olymp_vp_qualifying", "course_algorithms", "course_informatics")


@pytest.fixture
def thin_feed(agent_world: Neighbours, monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """The feed of this person has only the cards named in the returned list."""
    cards = list(FOUR_CARDS)

    async def get_feed(_: AsyncSession, **kwargs: Any) -> list[catalog.Opportunity]:
        excluded = set(kwargs.get("exclude_ids") or ())
        shown = [agent_world.catalog.opportunities[uid(name)] for name in cards if uid(name) not in excluded]
        return shown[: kwargs.get("limit", 20)]

    monkeypatch.setattr(catalog, "get_feed", get_feed)
    return cards


async def test_with_fewer_cards_than_the_setting_all_of_them_are_enough(
    client: Client, schoolgirl: uuid.UUID, agent_world: Neighbours, thin_feed: list[str], use_model: UseModel
) -> None:
    # Two of the four cards are marked: the other two are all that is left to ask for, not three.
    react(agent_world, liked=FOUR_CARDS[:2], disliked=())
    refused = await client.post("/api/agent/runs", json={"trigger": "suggest_goals"})
    assert (refused.status_code, refused.json()["detail"]) == (422, "Отметь ещё 2 в ленте, и я предложу цели")
    assert (await suggestions(client))["reactions_needed"] == 2

    react(agent_world, liked=FOUR_CARDS[:3], disliked=FOUR_CARDS[3:])
    assert (await suggestions(client))["reactions_needed"] == 0
    use_model(*script({**ITMO, "title": "Поступить в ИТМО", "why": "Нравятся олимпиады"}))

    run = await run_view(client, await start(client, "suggest_goals"))

    # The run itself agrees with the screen: four reactions are enough for it too.
    assert (run["status"], run["error"]) == ("succeeded", None)
    assert len((await suggestions(client))["suggested_goals"]) == 1


async def test_cards_the_person_marked_count_even_when_they_left_the_feed(
    client: Client, schoolgirl: uuid.UUID, agent_world: Neighbours, thin_feed: list[str]
) -> None:
    # Three marked cards are no longer shown, one new card is: four reachable, three given.
    react(agent_world, liked=("course_math", "course_python", "course_sql"), disliked=())
    del thin_feed[1:]

    assert (await suggestions(client))["reactions_needed"] == 1


async def test_with_an_empty_feed_one_reaction_is_still_asked_for(
    client: Client, schoolgirl: uuid.UUID, agent_world: Neighbours, thin_feed: list[str]
) -> None:
    agent_world.profile.reactions = {}
    thin_feed.clear()

    assert (await suggestions(client))["reactions_needed"] == 1
    refused = await client.post("/api/agent/runs", json={"trigger": "suggest_goals"})
    assert refused.json()["detail"] == "Отметь ещё 1 в ленте, и я предложу цели"


async def test_rich_feed_keeps_the_setting(
    client: Client, schoolgirl: uuid.UUID, agent_world: Neighbours, settings: Callable[..., None]
) -> None:
    react(agent_world, liked=("olymp_itmo",), disliked=())
    assert (await suggestions(client))["reactions_needed"] == 4
    settings(agent_suggest_min_reactions=3)
    assert (await suggestions(client))["reactions_needed"] == 2
