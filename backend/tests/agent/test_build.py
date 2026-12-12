"""Building routes for a goal: the fixed stages, the tools, what is stored and what is refused."""

import asyncio
import logging
import threading
import uuid
from collections.abc import Callable
from datetime import date
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from tests.agent.conftest import (
    BUILD_SCRIPT,
    Client,
    Conversation,
    Neighbours,
    ScriptedModel,
    answer,
    call,
    calls,
    explain_routes,
    messages_of,
    register,
    run_view,
    say,
    start,
    steps_of,
    tool_calls,
    unavailable,
)
from tests.planning.conftest import accept, create_internship_goal, create_university_goal, propose
from tnavigator.modules.agent.application.ports import ModelReply
from tnavigator.modules.agent.infrastructure.models import AgentRunModel
from tnavigator.modules.catalog import interface as catalog
from tnavigator.modules.planning.infrastructure.models import PlanVersionModel, StepModel

ALL_STAGES = ["understand", "search", "check", "assemble", "compare", "explain"]
ROUTE_UNAVAILABLE = "Сейчас не удалось подготовить маршрут. Каталог и сохранённый план доступны"
UP_TO_ASSEMBLE = BUILD_SCRIPT[:6]

type UseModel = Callable[..., ScriptedModel]


async def versions(session: AsyncSession) -> list[PlanVersionModel]:
    session.expire_all()
    return list(await session.scalars(select(PlanVersionModel).order_by(PlanVersionModel.number)))


async def test_build_walks_the_six_stages_and_proposes_checked_routes(
    client: Client, schoolgirl: uuid.UUID, use_model: UseModel, db_session: AsyncSession
) -> None:
    await create_university_goal(client)
    model = use_model(*BUILD_SCRIPT, explain_routes)

    run = await run_view(client, await start(client))

    assert (run["status"], run["error"], run["current_stage"]) == ("succeeded", None, None)
    assert run["completed_stages"] == ALL_STAGES
    stored = await versions(db_session)
    assert [(v.strategy, v.status, str(v.agent_run_id)) for v in stored] == [
        ("exams", "proposed", run["id"]),
        ("olympiads", "proposed", run["id"]),
        ("combined", "proposed", run["id"]),
    ]
    assert run["proposal_version_ids"] == [str(v.id) for v in stored]
    # The words are the model's, the numbers in them came from the comparison made by code.
    assert [v.summary for v in stored] == [
        "Через экзамены: шагов 3",
        "Через олимпиады: шагов 5",
        "Комбинированный: шагов 8",
    ]
    assert [(v.metrics or {})["risk"] for v in stored] == [
        "Нагрузка ровная",
        "Всё зависит от результата олимпиады",
        "Нагрузка ровная",
    ]
    explanation = (
        "Собрал маршруты: «Через экзамены», до 12 ч в неделю; «Через олимпиады», до 13.3 ч в неделю; "
        "«Комбинированный», до 13.6 ч в неделю"
    )
    assert run["message"] == explanation
    assert await messages_of(db_session, schoolgirl) == [("assistant", explanation)]
    assert model.steps == []


async def test_every_stage_and_tool_call_of_a_run_is_recorded(
    client: Client, schoolgirl: uuid.UUID, use_model: UseModel, db_session: AsyncSession
) -> None:
    await create_university_goal(client)
    use_model(*BUILD_SCRIPT, explain_routes, tokens=(100, 20))

    run_id = await start(client)
    await run_view(client, run_id)

    assert await tool_calls(db_session, run_id) == [
        ("understand", "get_profile"),
        ("understand", "get_goal"),
        ("search", "search_opportunities"),
        ("check", "get_admission"),
        ("assemble", "propose_strategies"),
        ("compare", "compare_strategies"),
    ]
    rows = await steps_of(db_session, run_id)
    assert [row.seq for row in rows] == list(range(len(rows)))
    assert (rows[0].stage, rows[-1].stage) == ("input", "result")
    searched = next(row for row in rows if row.tool == "search_opportunities")
    assert searched.input == {"arguments": {"kinds": ["olympiad", "course"]}}
    assert searched.output is not None
    assert searched.output["count"] == len(searched.output["opportunities"]) > 0
    assert searched.error is None
    assert searched.duration_ms is not None
    asked = [row for row in rows if row.tool == "model"]
    assert len(asked) == 11
    assert asked[0].output == {
        "content": None,
        "tool_calls": [{"name": "get_profile", "arguments": {}}, {"name": "get_goal", "arguments": {}}],
        "tokens_in": 100,
        "tokens_out": 20,
    }
    stage_rows = [row for row in rows if row.tool is None and row.stage in ALL_STAGES]
    assert [row.stage for row in stage_rows] == ALL_STAGES
    assert stage_rows[0].output == {"note": "Десятиклассница, цель: поступить на программную инженерию."}
    run = await db_session.get(AgentRunModel, uuid.UUID(run_id))
    assert run is not None
    assert (run.model, run.tokens_in, run.tokens_out) == ("scripted", 1100, 220)
    assert run.started_at is not None
    assert run.finished_at is not None


async def test_stage_in_progress_and_passed_stages_are_visible_while_the_run_goes(
    client: Client, schoolgirl: uuid.UUID, use_model: UseModel
) -> None:
    await create_university_goal(client)
    model = use_model(*BUILD_SCRIPT, explain_routes)
    model.gate = threading.Event()

    run_id = await start(client)
    while not model.asked:
        await asyncio.sleep(0.01)
    first = (await client.get(f"/api/agent/runs/{run_id}")).json()
    panel = (await client.get("/api/agent/chat")).json()
    # Let the first stage pass and hold the run on the first call of the second one.
    model.gate.set()
    while len(model.asked) < 3:
        await asyncio.sleep(0.01)
    model.gate = threading.Event()
    while len(model.asked) < 4:
        await asyncio.sleep(0.01)
    later = (await client.get(f"/api/agent/runs/{run_id}")).json()
    model.gate.set()
    done = await run_view(client, run_id)

    assert (first["status"], first["current_stage"], first["completed_stages"]) == ("running", "understand", [])
    assert panel["active_run"]["id"] == run_id
    assert later["current_stage"] in ("search", "check")
    assert later["completed_stages"][0] == "understand"
    assert (done["status"], done["current_stage"]) == ("succeeded", None)
    assert (await client.get("/api/agent/chat")).json()["active_run"] is None


async def test_tool_of_another_stage_is_refused_and_the_model_is_told(
    client: Client, schoolgirl: uuid.UUID, use_model: UseModel, db_session: AsyncSession
) -> None:
    await create_university_goal(client)
    seen: list[dict[str, Any]] = []

    def after_refusal(conversation: Conversation) -> ModelReply:
        seen.append(conversation.result("propose_strategies"))
        return say("Нашёл курсы.")

    use_model(
        *BUILD_SCRIPT[:2],
        # Storing routes is not a tool of the search stage.
        calls("propose_strategies"),
        after_refusal,
        *BUILD_SCRIPT[4:],
        explain_routes,
    )

    run_id = await start(client)
    run = await run_view(client, run_id)

    assert seen == [{"error": "На этом этапе нет инструмента «propose_strategies»"}]
    refused = next(r for r in await steps_of(db_session, run_id) if r.tool == "propose_strategies")
    assert (refused.stage, refused.error) == ("search", "На этом этапе нет инструмента «propose_strategies»")
    assert run["status"] == "succeeded"


async def test_profile_and_goal_are_read_by_code_when_the_model_did_not_ask(
    client: Client, schoolgirl: uuid.UUID, use_model: UseModel, db_session: AsyncSession
) -> None:
    await create_university_goal(client)
    model = use_model(say("Всё понятно."), *BUILD_SCRIPT[2:], explain_routes)

    run_id = await start(client)
    run = await run_view(client, run_id)

    assert run["status"] == "succeeded"
    by_code = [r for r in await steps_of(db_session, run_id) if r.input and r.input.get("by") == "code"]
    assert [(r.stage, r.tool) for r in by_code] == [("understand", "get_profile"), ("understand", "get_goal")]
    # What code has read is given to the model as well.
    assert any(text.startswith("Данные инструмента get_goal:") for text in model.instructions())


async def test_without_a_goal_the_run_asks_for_one_and_builds_nothing(
    client: Client, schoolgirl: uuid.UUID, use_model: UseModel, db_session: AsyncSession
) -> None:
    model = use_model(*BUILD_SCRIPT[:2])

    run = await run_view(client, await start(client))

    assert (run["status"], run["error"]) == ("failed", "goal_required")
    assert run["message"] == "У тебя пока нет цели. Выбери её, и я построю маршрут"
    assert run["completed_stages"] == []
    assert len(model.asked) == 2
    assert await versions(db_session) == []


async def test_without_a_profile_the_person_gets_a_pointed_question_instead_of_a_guess(
    client: Client, agent_world: Neighbours, use_model: UseModel
) -> None:
    await register(client)
    use_model(*BUILD_SCRIPT[:2])

    run = await run_view(client, await start(client))

    assert (run["status"], run["error"]) == ("failed", "profile_required")
    assert run["message"] == (
        "Сначала ответь на несколько вопросов о себе: класс или курс и сколько часов в неделю у тебя есть"
    )


# --- the check by code and the single repair ----------------------------------------------------------


async def test_route_that_fails_the_check_is_repaired_once(
    client: Client, schoolgirl: uuid.UUID, agent_world: Neighbours, use_model: UseModel, db_session: AsyncSession
) -> None:
    agent_world.profile.onboard(schoolgirl, hours=6)
    await create_university_goal(client)
    model = use_model(
        *UP_TO_ASSEMBLE,
        call("propose_strategies", strategies=["combined"]),
        # The stage is closed after the failed check; the repair is a new instruction with the errors.
        call("propose_strategies", strategies=["exams"]),
        say("Оставил маршрут через экзамены."),
        *BUILD_SCRIPT[8:],
        explain_routes,
    )

    run_id = await start(client)
    run = await run_view(client, run_id)

    assert run["status"] == "succeeded", run
    assert [(v.strategy, v.status) for v in await versions(db_session)] == [("exams", "proposed")]
    repair = next(text for text in model.instructions() if text.startswith("Маршрут не прошёл проверку кодом"))
    assert '"code": "week_overload"' in repair
    assert "У тебя одна попытка исправить" in repair
    assert [tool for stage, tool in await tool_calls(db_session, run_id) if stage == "assemble"] == [
        "propose_strategies",
        "propose_strategies",
    ]


async def test_route_that_fails_the_check_twice_is_refused_and_the_accepted_plan_stays(
    client: Client, schoolgirl: uuid.UUID, agent_world: Neighbours, use_model: UseModel, db_session: AsyncSession
) -> None:
    await create_university_goal(client)
    proposals = await propose(client, strategies=["exams", "olympiads"])
    await accept(client, proposals["versions"][0])
    waiting = await propose(client, strategies=["olympiads"])
    agent_world.profile.onboard(schoolgirl, hours=6)
    model = use_model(
        *UP_TO_ASSEMBLE,
        call("propose_strategies", strategies=["combined"]),
        call("propose_version", strategy="combined"),
    )

    run = await run_view(client, await start(client))

    assert (run["status"], run["error"]) == ("failed", "plan_invalid")
    assert run["message"] == (
        "Маршрут не прошёл проверку, поэтому я его не показываю. Прежний план остаётся в силе. "
        "Он не помещается в твои часы. Можно убрать один из вариантов цели, заменить шаг на более лёгкий "
        "или добавить часы в неделю: выбери, и я соберу маршрут заново"
    )
    assert run["proposal_version_ids"] == []
    assert model.steps == []
    statuses = {v.number: v.status for v in await versions(db_session)}
    # Nothing new is stored, the accepted version is in force, and the proposal that waited still waits.
    assert statuses == {1: "accepted", 2: "superseded", waiting["versions"][0]["number"]: "proposed"}


async def test_run_that_proposes_nothing_is_nudged_once_and_then_refused(
    client: Client, schoolgirl: uuid.UUID, use_model: UseModel, db_session: AsyncSession
) -> None:
    await create_university_goal(client)
    model = use_model(*UP_TO_ASSEMBLE, say("Маршруты готовы."), say("Точно готовы."))

    run = await run_view(client, await start(client))

    assert (run["status"], run["error"]) == ("failed", "plan_invalid")
    assert run["message"] == "Маршрут не прошёл проверку, поэтому я его не показываю. Прежний план остаётся в силе"
    assert any(text.startswith("Ни один маршрут не предложен") for text in model.instructions())
    assert await versions(db_session) == []


async def test_draft_shows_the_errors_of_the_check_without_storing_or_ending_the_stage(
    client: Client, schoolgirl: uuid.UUID, agent_world: Neighbours, use_model: UseModel, db_session: AsyncSession
) -> None:
    agent_world.profile.onboard(schoolgirl, hours=6)
    await create_university_goal(client)
    drafts: list[dict[str, Any]] = []

    def read_draft(conversation: Conversation) -> ModelReply:
        drafts.append(conversation.result("build_draft"))
        return call("propose_strategies", strategies=["exams"])

    use_model(
        *UP_TO_ASSEMBLE,
        call("build_draft", strategy="combined"),
        read_draft,
        say("Через экзамены помещается."),
        *BUILD_SCRIPT[8:],
        explain_routes,
    )

    run = await run_view(client, await start(client))

    assert run["status"] == "succeeded"
    assert (drafts[0]["valid"], {e["code"] for e in drafts[0]["errors"]}) == (False, {"week_overload"})
    assert drafts[0]["errors"][0]["details"]["options"] == ["remove_variant", "replace_step", "add_hours"]
    assert [v.strategy for v in await versions(db_session)] == ["exams"]


async def test_more_hours_are_the_persons_choice_and_the_agent_cannot_add_them(
    client: Client, schoolgirl: uuid.UUID, agent_world: Neighbours, use_model: UseModel, db_session: AsyncSession
) -> None:
    agent_world.profile.onboard(schoolgirl, hours=6)
    await create_university_goal(client)
    refused: list[dict[str, Any]] = []

    def read_refusal(conversation: Conversation) -> ModelReply:
        refused.append(conversation.result("propose_version"))
        return say("Не получилось.")

    use_model(
        *UP_TO_ASSEMBLE,
        call("propose_version", strategy="combined", hours_per_week=14),
        read_refusal,
        say("Не получилось."),
    )

    run = await run_view(client, await start(client))

    assert refused == [{"error": "Часы в неделю меняет только сам человек: предложи ему этот выбор в объяснении"}]
    assert run["error"] == "plan_invalid"
    assert await versions(db_session) == []


async def test_route_is_checked_again_when_it_is_stored(
    client: Client, schoolgirl: uuid.UUID, agent_world: Neighbours, use_model: UseModel, db_session: AsyncSession
) -> None:
    await create_university_goal(client)

    def catalog_moves_on(conversation: Conversation) -> ModelReply:
        # The course closed while the model was writing: what passed as a draft does not pass any more.
        agent_world.catalog.change("course_math", status=catalog.OpportunityStatus.ARCHIVED)
        return explain_routes(conversation)

    use_model(
        *UP_TO_ASSEMBLE,
        call(
            "propose_strategies",
            strategies=["exams"],
            candidate_opportunity_ids=[
                str(uuid.uuid5(uuid.NAMESPACE_DNS, f"tnav-test.{name}"))
                for name in ("course_math", "course_informatics", "course_russian")
            ],
        ),
        say("Маршрут собран."),
        *BUILD_SCRIPT[8:],
        catalog_moves_on,
    )

    run = await run_view(client, await start(client))

    assert (run["status"], run["error"]) == ("failed", "plan_invalid")
    assert await versions(db_session) == []
    assert list(await db_session.scalars(select(StepModel))) == []
    assert await messages_of(db_session, schoolgirl) == []


async def test_new_build_replaces_the_routes_proposed_before(
    client: Client, schoolgirl: uuid.UUID, use_model: UseModel, db_session: AsyncSession
) -> None:
    await create_university_goal(client)
    await propose(client)
    use_model(*UP_TO_ASSEMBLE, call("propose_strategies", strategies=["exams"]), *BUILD_SCRIPT[7:], explain_routes)

    run = await run_view(client, await start(client))

    assert run["status"] == "succeeded"
    assert [(v.number, v.strategy, v.status) for v in await versions(db_session)] == [
        (1, "exams", "superseded"),
        (2, "olympiads", "superseded"),
        (3, "combined", "superseded"),
        (4, "exams", "proposed"),
    ]


# --- facts only from tools ----------------------------------------------------------------------------


async def test_explanation_with_a_made_up_number_is_sent_back_once(
    client: Client, schoolgirl: uuid.UUID, use_model: UseModel, db_session: AsyncSession
) -> None:
    await create_university_goal(client)
    made_up = answer(message="Через экзамены хватит 9 часов в неделю, срок подачи 17 апреля.", routes=[])
    model = use_model(*BUILD_SCRIPT, made_up, explain_routes)

    run_id = await start(client)
    run = await run_view(client, run_id)

    assert run["status"] == "succeeded"
    assert run["message"].startswith("Собрал маршруты: «Через экзамены», до 12 ч в неделю")
    rewrite = model.instructions()[-1]
    assert rewrite.startswith(
        "В твоём тексте есть значения, которых не было в ответах инструментов: дата 17 апреля; число 9."
    )
    checks = [r.output for r in await steps_of(db_session, run_id) if r.tool == "grounding_check"]
    assert checks == [{"violations": ["дата 17 апреля", "число 9"]}, {"violations": []}]


async def test_explanation_that_fails_twice_is_replaced_by_words_written_by_code(
    client: Client, schoolgirl: uuid.UUID, use_model: UseModel, db_session: AsyncSession
) -> None:
    await create_university_goal(client)
    made_up = answer(
        message="С олимпиадой пройдёшь без экзаменов, проходной 310.",
        routes=[{"strategy": "exams", "summary": "Всего 99 часов", "risk": "Низкий"}],
    )
    use_model(*BUILD_SCRIPT, made_up, made_up)

    run = await run_view(client, await start(client))

    # The routes passed the check, so they are proposed; only the model's words are dropped.
    assert run["status"] == "succeeded"
    assert run["message"] == (
        "Собрал маршруты для сравнения. «Через экзамены»: шагов 3, до 12 ч в неделю. "
        "«Через олимпиады»: шагов 5, до 13.3 ч в неделю. «Комбинированный»: шагов 8, до 13.6 ч в неделю"
    )
    stored = await versions(db_session)
    assert stored[0].summary == "Через экзамены: шагов 3, до 12 ч в неделю, общих шагов 100%"
    assert all("risk" not in (v.metrics or {}) for v in stored)


async def test_reply_that_is_not_json_is_asked_for_again_and_then_the_run_fails(
    client: Client, schoolgirl: uuid.UUID, use_model: UseModel, db_session: AsyncSession
) -> None:
    await create_university_goal(client)
    model = use_model(*BUILD_SCRIPT, say("Вот маршруты, смотри."), say("Ну смотри же."))

    run = await run_view(client, await start(client))

    assert (run["status"], run["error"], run["message"]) == ("failed", "bad_reply", ROUTE_UNAVAILABLE)
    assert model.instructions()[-1] == "Ответь одним объектом JSON, без пояснений вокруг и без вызова инструментов."
    assert await versions(db_session) == []


# --- the ceiling of a run and an unavailable model ----------------------------------------------------


async def test_run_over_the_ceiling_of_model_calls_ends_as_limit_exceeded_and_gives_nothing(
    client: Client, schoolgirl: uuid.UUID, use_model: UseModel, settings: Callable[..., None], db_session: AsyncSession
) -> None:
    await create_university_goal(client)
    settings(agent_max_model_calls=8)
    model = use_model(*BUILD_SCRIPT, explain_routes)

    run = await run_view(client, await start(client))

    # The routes were assembled already, but an unfinished run gives out nothing.
    assert (run["status"], run["error"], run["message"]) == ("limit_exceeded", "limit_exceeded", ROUTE_UNAVAILABLE)
    assert len(model.asked) == 8
    assert run["completed_stages"] == ["understand", "search", "check", "assemble"]
    assert await versions(db_session) == []
    assert await messages_of(db_session, schoolgirl) == []


async def test_run_over_the_ceiling_of_tokens_ends_as_limit_exceeded(
    client: Client, schoolgirl: uuid.UUID, use_model: UseModel, settings: Callable[..., None], db_session: AsyncSession
) -> None:
    await create_university_goal(client)
    settings(agent_max_tokens=1000)
    model = use_model(*BUILD_SCRIPT, explain_routes, tokens=(400, 100))

    run_id = await start(client)
    run = await run_view(client, run_id)

    assert run["status"] == "limit_exceeded"
    assert len(model.asked) == 2
    stored = await db_session.get(AgentRunModel, uuid.UUID(run_id))
    assert stored is not None
    assert (stored.tokens_in, stored.tokens_out) == (800, 200)


async def test_run_over_the_ceiling_of_time_ends_as_limit_exceeded(
    client: Client, schoolgirl: uuid.UUID, use_model: UseModel, settings: Callable[..., None], db_session: AsyncSession
) -> None:
    await create_university_goal(client)
    settings(agent_max_seconds=0.3)
    model = use_model(*BUILD_SCRIPT, explain_routes)
    model.gate = threading.Event()  # the model never answers

    run = await run_view(client, await start(client))

    assert (run["status"], run["error"], run["message"]) == ("limit_exceeded", "limit_exceeded", ROUTE_UNAVAILABLE)
    assert await versions(db_session) == []


async def test_stage_is_closed_when_the_model_keeps_calling_tools(
    client: Client, schoolgirl: uuid.UUID, use_model: UseModel, settings: Callable[..., None]
) -> None:
    await create_university_goal(client)
    settings(agent_stage_max_steps=2)
    model = use_model(
        *BUILD_SCRIPT[:2],
        call("search_opportunities", kinds=["course"]),
        call("search_opportunities", kinds=["olympiad"]),
        say("Нашёл курсы и олимпиады."),
        *BUILD_SCRIPT[4:],
        explain_routes,
    )

    run = await run_view(client, await start(client))

    assert run["status"] == "succeeded"
    closing = next(c for c in model.asked if c.last.startswith("Этап закончен"))
    assert closing.tools == []


async def test_unavailable_model_gives_the_honest_line_and_no_plan(
    client: Client, schoolgirl: uuid.UUID, use_model: UseModel, db_session: AsyncSession
) -> None:
    await create_university_goal(client)
    use_model(*BUILD_SCRIPT[:4], unavailable)

    run_id = await start(client)
    run = await run_view(client, run_id)

    assert (run["status"], run["error"], run["message"]) == ("failed", "model_unavailable", ROUTE_UNAVAILABLE)
    assert await versions(db_session) == []
    failed_call = [r for r in await steps_of(db_session, run_id) if r.tool == "model"][-1]
    assert failed_call.error == "the model did not answer: APIConnectionError"
    # The saved plan and the catalog keep working without the model.
    assert (await client.get("/api/planning/goal")).status_code == 200
    assert (await propose(client))["versions"] != []


async def test_without_a_configured_model_the_run_is_refused_at_once(
    client: Client, schoolgirl: uuid.UUID, db_session: AsyncSession
) -> None:
    await create_university_goal(client)

    run_id = await start(client)
    run = await run_view(client, run_id)

    assert (run["status"], run["error"], run["message"]) == ("failed", "model_unavailable", ROUTE_UNAVAILABLE)
    assert [(r.stage, r.error) for r in await steps_of(db_session, run_id)][-1] == (
        "result",
        "the model is not configured",
    )


async def test_exploration_goal_is_created_and_gets_a_route_of_easy_steps(
    client: Client, schoolgirl: uuid.UUID, use_model: UseModel, db_session: AsyncSession
) -> None:
    use_model(*BUILD_SCRIPT, explain_routes)

    started = await client.post("/api/agent/exploration")
    assert started.status_code == 201, started.text
    run = await run_view(client, started.json()["id"])

    goal = (await client.get("/api/planning/goal")).json()
    assert (goal["type"], goal["title"]) == ("exploration", "Попробовать разные направления")
    assert run["status"] == "succeeded", run
    stored = await versions(db_session)
    assert [(v.strategy, v.status) for v in stored] == [("custom", "proposed")]
    assert 1 <= (stored[0].metrics or {})["steps_total"] <= 3


async def test_exploration_is_not_started_over_a_goal_the_person_has_chosen(
    client: Client, schoolgirl: uuid.UUID
) -> None:
    await create_university_goal(client)

    started = await client.post("/api/agent/exploration")

    assert (started.status_code, started.json()["code"]) == (409, "goal_exists")


def test_today_of_the_world_is_fixed() -> None:
    # The scripts above quote hours and dates that depend on it.
    from tests.planning.world import TODAY  # noqa: PLC0415

    assert date(2026, 12, 14) == TODAY


async def test_build_is_not_started_for_a_goal_the_profile_does_not_fit(
    client: Client, schoolgirl: uuid.UUID, use_model: UseModel, db_session: AsyncSession
) -> None:
    # Both internships are for college students, and she is at school: no route can pass the check.
    await create_internship_goal(client, "tbank_internship", "yandex_internship")
    model = use_model()

    response = await client.post("/api/agent/runs", json={"trigger": "build"})

    assert (response.status_code, response.json()["code"]) == (409, "goal_unreachable")
    assert response.json()["detail"] == (
        "Маршрут к этой цели сейчас не построить. «tbank_internship»: она для студентов колледжей. "
        "«yandex_internship»: она для студентов колледжей. Поменяй это в профиле или выбери другую цель"
    )
    assert (await db_session.scalars(select(AgentRunModel))).all() == []
    assert model.asked == []


async def test_build_goes_on_when_one_variant_of_the_goal_is_within_reach(
    client: Client, student: uuid.UUID, use_model: UseModel
) -> None:
    await create_internship_goal(client, "tbank_internship")
    use_model(*BUILD_SCRIPT[:2])

    response = await client.post("/api/agent/runs", json={"trigger": "build"})

    assert response.status_code == 201, response.text


async def test_a_run_that_ends_without_a_result_says_why_in_the_log(
    client: Client, schoolgirl: uuid.UUID, use_model: UseModel, caplog: pytest.LogCaptureFixture
) -> None:
    use_model(*BUILD_SCRIPT[:2])

    with caplog.at_level(logging.WARNING, logger="tnavigator.modules.agent"):
        run_id = await start(client)
        await run_view(client, run_id)

    assert f"Agent run {run_id} ended: goal_required" in caplog.text


async def test_a_change_asked_in_the_dialog_for_a_goal_out_of_reach_is_answered_with_the_reason(
    client: Client, schoolgirl: uuid.UUID, use_model: UseModel
) -> None:
    await create_internship_goal(client, "tbank_internship")
    model = use_model(answer(intent="change"))

    sent = await client.post("/api/agent/chat", json={"content": "Убери из плана курс"})
    run = await run_view(client, sent.json()["active_run"]["id"])

    assert (run["status"], run["error"]) == ("failed", "goal_unreachable")
    assert run["message"] == (
        "Маршрут к этой цели сейчас не построить: ты не подходишь под условия самой цели. "
        "«tbank_internship»: она для студентов колледжей. Поменяй это в профиле или выбери другую цель"
    )
    assert len(model.asked) == 1


async def test_explanation_that_copies_tool_fields_is_sent_back_for_plain_words(
    client: Client, schoolgirl: uuid.UUID, use_model: UseModel, db_session: AsyncSession
) -> None:
    await create_university_goal(client)
    copied = answer(message="Через экзамены: деньги 0, доля общих шагов 1.0, hours_per_week_capacity 12.", routes=[])
    model = use_model(*BUILD_SCRIPT, copied, explain_routes)

    run_id = await start(client)
    run = await run_view(client, run_id)

    assert run["status"] == "succeeded"
    assert "Текст читает человек, а не программа" in model.instructions()[-1]
    checks = [r.output for r in await steps_of(db_session, run_id) if r.tool == "grounding_check"]
    assert (checks[0] or {}).get("jargon") == [
        "служебное имя «hours_per_week_capacity»",
        "доля «1.0»: скажи в процентах или словами",
        "«деньги 0»: скажи «бесплатно»",
    ]
    assert checks[1] == {"violations": []}
