"""The agent on the real modules: the hand-verified catalog, the real profile, planning and events.

Only the language model is scripted. Everything the script "says" is taken from what the real tools returned.
"""

from collections.abc import Callable
from datetime import UTC, date, datetime
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from tests.agent.conftest import (
    Client,
    Conversation,
    ScriptedModel,
    answer,
    ask,
    call,
    calls,
    explain_routes,
    run_view,
    say,
    start,
    steps_of,
    tool_calls,
)
from tests.planning.conftest import register
from tnavigator.modules.accompaniment.infrastructure.models import EventModel
from tnavigator.modules.agent.application import clock as agent_clock
from tnavigator.modules.agent.application.ports import ModelReply
from tnavigator.modules.catalog import interface as catalog
from tnavigator.modules.planning.application import clock as planning_clock

type UseModel = Callable[..., ScriptedModel]

ANSWERS = {
    "track": "school",
    "grade": 10,
    "region": "Москва",
    "hours_per_week": 8,
    "paid_prep": False,
    "paid_tuition": True,
}


@pytest.fixture
async def real_catalog(db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch) -> None:
    await catalog.load_fixture_catalog(db_session)
    await db_session.commit()
    # Registration for the olympiads of the data set closes on 25 September 2026.
    for clock in (planning_clock, agent_clock):
        monkeypatch.setattr(clock, "today", lambda: date(2026, 9, 1))
        monkeypatch.setattr(clock, "now", lambda: datetime(2026, 9, 1, 9, 0, tzinfo=UTC))


def pick_programs(conversation: Conversation) -> ModelReply:
    """The model reads the search results and asks for the details of what it found."""
    found = conversation.result("search_programs")["programs"]
    assert found, "the real catalog has programs called «Программная инженерия»"
    return call("get_program_details", program_id=found[0]["id"])


def why_math(conversation: Conversation) -> ModelReply:
    plan = conversation.result("get_plan")["accepted"]
    step = next(s for s in plan["steps"] if s["title"] == "Подготовка к экзамену: математика")
    return answer(
        message="Математика входит в экзамены обеих твоих программ, поэтому подготовка к ней стоит в плане. "
        f"На шаг заложено {step['hours_planned']:g} ч."
    )


async def test_schoolgirl_gets_a_route_and_talks_to_the_agent_on_the_real_catalog(
    client: Client, real_catalog: None, use_model: UseModel, db_session: AsyncSession
) -> None:
    user_id = await register(client)
    await client.put("/api/profile", json=ANSWERS)
    programs = await catalog.search_programs(db_session, text="Программная инженерия")
    hse = next(p.id for p in programs if "ВШЭ" in p.organization_name and p.name == "Программная инженерия")
    itmo = next(
        p.id
        for p in await catalog.search_programs(db_session, text="Компьютерные технологии")
        if "ИТМО" in p.organization_name
    )
    created = await client.post(
        "/api/planning/goal",
        json={"type": "university", "title": "Поступить на программирование", "program_ids": [str(hse), str(itmo)]},
    )
    assert created.status_code == 201, created.text

    # --- the route is built ---
    use_model(
        calls("get_profile", "get_goal"),
        say("Десятиклассница из Москвы, цель: две программы по программированию."),
        call("search_programs", text="Программная инженерия"),
        pick_programs,
        call("search_opportunities", kinds=["olympiad", "course"]),
        say("Курсов к экзаменам в каталоге нет, олимпиады есть."),
        calls("get_admission"),
        say("Баллов пока нет, разрыв неизвестен."),
        calls("propose_strategies"),
        say("Собрано три маршрута."),
        calls("compare_strategies"),
        say("Сравнил три маршрута."),
        explain_routes,
    )
    run_id = await start(client)
    run = await run_view(client, run_id)

    assert (run["status"], run["error"]) == ("succeeded", None), run
    assert run["completed_stages"] == ["understand", "search", "check", "assemble", "compare", "explain"]
    recorded = await steps_of(db_session, run_id)
    by_tool = {r.tool: r.output for r in recorded if r.output is not None}
    # The tools read the real modules: the profile the person filled in and the goal she created.
    assert by_tool["get_profile"]["profile"]["hours_per_week"] == ANSWERS["hours_per_week"]
    assert {v["program_id"] for v in by_tool["get_goal"]["goal"]["variants"]} == {str(hse), str(itmo)}
    assert by_tool["get_program_details"]["program"]["name"] == "Программная инженерия"
    assert by_tool["search_opportunities"]["opportunities"]
    # The real catalog has no exam courses, and «Высшая проба» is tied to the HSE program by the university's
    # document, so the planner gives three routes, and the agent proposes exactly what the planner checked.
    proposed = (await client.get("/api/planning/plan")).json()["proposed"]
    assert [v["strategy"] for v in proposed] == ["exams", "olympiads", "combined"]
    route = proposed[0]
    assert run["proposal_version_ids"] == [v["id"] for v in proposed]
    assert {s["title"] for s in route["steps"]} == {
        "Подготовка к экзамену: информатика",
        "Подготовка к экзамену: математика",
        "Подготовка к экзамену: русский язык",
    }
    assert route["summary"] == "Через экзамены: шагов 3"
    assert route["metrics"]["risk"] == "Нагрузка ровная"
    # Admission rules of the year are not published: the route says so instead of hiding it.
    assert route["feasibility"] == "conditional"
    validation = (await client.get(f"/api/planning/plan/versions/{route['id']}/validation")).json()
    assert validation == []
    assert run["message"].startswith("Собрал маршруты: «Через экзамены», до ")

    # --- the person accepts it and asks why ---
    accepted = await client.post(f"/api/planning/plan/versions/{route['id']}/accept", json={"based_on_number": None})
    assert accepted.status_code == 200, accepted.text
    use_model(calls("get_plan"), answer(intent="why"), calls("get_plan", "get_admission"), say("Понятно."), why_math)

    state = await ask(client, "Почему в плане математика?")

    reply = state["messages"][-1]
    assert reply["role"] == "assistant"
    assert reply["content"].startswith("Математика входит в экзамены обеих твоих программ")
    assert await tool_calls(db_session, reply["run_id"]) == [
        ("understand", "get_plan"),
        ("check", "get_plan"),
        ("check", "get_admission"),
    ]

    # --- a number the catalog does not have never reaches her ---
    made_up = answer(message="В прошлом году на бюджет ВШЭ проходили с 311 баллами, тебе хватит.")
    use_model(answer(intent="why"), calls("get_admission"), say("Понятно."), made_up, made_up)

    state = await ask(client, "А сколько баллов нужно?")

    assert state["messages"][-1]["content"] == (
        "Не получилось подготовить ответ, в котором я уверен. Сроки и шаги видны на экране маршрута"
    )

    # --- news of the person becomes a real event ---
    use_model(
        answer(intent="news"),
        call("record_news", type="time_changed", summary="Теперь есть 5 часов в неделю", hours_per_week=5),
        say("Записал."),
        answer(message="Записал: теперь у тебя 5 часов в неделю. Если это меняет план, пришлю новую версию."),
    )

    state = await ask(client, "У меня теперь только 5 часов в неделю")

    assert state["messages"][-1]["content"].startswith("Записал: теперь у тебя 5 часов в неделю")
    events = list(await db_session.scalars(select(EventModel).where(EventModel.type == "time_changed")))
    assert [(e.user_id, e.origin) for e in events] == [(user_id, "user")]
    payload: dict[str, Any] = events[0].payload or {}
    assert (payload["hours_per_week"], payload["via"]) == (5, "chat")
    # The accepted plan is still the one she accepted.
    plan = (await client.get("/api/planning/plan")).json()
    assert plan["accepted"]["id"] == route["id"]
