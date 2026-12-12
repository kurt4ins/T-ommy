"""The dialog panel: why-questions, news of the person, change requests with confirmation, and refusals."""

import uuid
from collections.abc import Callable
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from tests.agent.conftest import (
    Client,
    Conversation,
    Neighbours,
    ScriptedModel,
    answer,
    ask,
    call,
    calls,
    say,
    steps_of,
    tool_calls,
    unavailable,
)
from tests.planning import world
from tests.planning.conftest import accept, by_title, create_university_goal, propose, sign_in_as_someone_else
from tests.planning.world import uid
from tnavigator.modules.agent.application.ports import ModelReply
from tnavigator.modules.planning.infrastructure.models import PlanVersionModel

type UseModel = Callable[..., ScriptedModel]

ANSWER_UNAVAILABLE = "Сейчас не удалось подготовить ответ. Каталог и сохранённый план доступны"


async def accepted_plan(client: Client, strategy: str = "combined") -> dict[str, Any]:
    await create_university_goal(client)
    version = (await propose(client, strategies=[strategy]))["versions"][0]
    return await accept(client, version)


def texts(state: dict[str, Any]) -> list[tuple[str, str]]:
    return [(m["role"], m["content"]) for m in state["messages"]]


def why_olympiad(conversation: Conversation) -> ModelReply:
    plan = conversation.result("get_plan")["accepted"]
    step = next(s for s in plan["steps"] if s["title"] == "olymp_itmo")
    return answer(
        message="Олимпиада ИТМО стоит в плане, потому что даёт льготу в одной из твоих программ. "
        f"Срок {step['deadline_on']}."
    )


async def test_why_question_is_answered_from_the_plan(
    client: Client, schoolgirl: uuid.UUID, use_model: UseModel, db_session: AsyncSession
) -> None:
    await accepted_plan(client)
    model = use_model(
        calls("get_plan"),
        answer(intent="why"),
        calls("get_plan", "get_admission"),
        say("Олимпиада ИТМО служит программе itmo_ai."),
        why_olympiad,
    )

    state = await ask(client, "Почему в плане олимпиада ИТМО?")

    assert texts(state) == [
        ("user", "Почему в плане олимпиада ИТМО?"),
        (
            "assistant",
            "Олимпиада ИТМО стоит в плане, потому что даёт льготу в одной из твоих программ. Срок 2027-02-28.",
        ),
    ]
    question, reply = state["messages"]
    assert question["run_id"] == reply["run_id"]
    assert reply["proposal_version_id"] is None
    assert state["active_run"] is None
    run = (await client.get(f"/api/agent/runs/{reply['run_id']}")).json()
    assert (run["trigger"], run["status"]) == ("chat", "succeeded")
    assert run["completed_stages"] == ["understand", "check", "explain"]
    assert "Новое сообщение человека:\n«Почему в плане олимпиада ИТМО?»" in model.instructions()[0]
    assert await tool_calls(db_session, reply["run_id"]) == [
        ("understand", "get_plan"),
        ("check", "get_plan"),
        ("check", "get_admission"),
    ]


async def test_earlier_messages_of_the_dialog_are_given_to_the_model(
    client: Client, schoolgirl: uuid.UUID, use_model: UseModel
) -> None:
    await accepted_plan(client)
    use_model(answer(intent="off_topic"))
    await ask(client, "Расскажи анекдот")
    model = use_model(answer(intent="off_topic"))

    await ask(client, "А стихи?")

    assert model.instructions()[0].startswith(
        "Предыдущие сообщения диалога:\nuser: Расскажи анекдот\nassistant: Я помогаю только с маршрутом к цели"
    )


async def test_answer_with_a_made_up_date_never_reaches_the_person(
    client: Client, schoolgirl: uuid.UUID, use_model: UseModel
) -> None:
    await accepted_plan(client)
    made_up = answer(message="Регистрация на олимпиаду закрывается 3 февраля, нужно 85 баллов.")
    use_model(answer(intent="why"), say("Фактов достаточно."), made_up, made_up)

    state = await ask(client, "Когда регистрация на олимпиаду?")

    assert texts(state)[-1] == (
        "assistant",
        "Не получилось подготовить ответ, в котором я уверен. Сроки и шаги видны на экране маршрута",
    )
    run = (await client.get(f"/api/agent/runs/{state['messages'][-1]['run_id']}")).json()
    assert (run["status"], run["error"]) == ("failed", "ungrounded_answer")


async def test_what_if_is_answered_with_numbers_counted_by_planning_and_nothing_is_stored(
    client: Client, schoolgirl: uuid.UUID, agent_world: Neighbours, use_model: UseModel
) -> None:
    agent_world.profile.scores = [
        world.exam_score("math", 80), world.exam_score("russian", 80), world.exam_score("informatics", 80)
    ]  # fmt: skip
    await accepted_plan(client)

    def tell(conversation: Conversation) -> ModelReply:
        scenario = conversation.result("what_if")["scenario"]
        return answer(message=f"Если математика станет {scenario['score_after']}, разрыв с проходным изменится.")

    use_model(answer(intent="why"), call("what_if", subject="math", delta=-15), say("Посчитано."), tell)

    state = await ask(client, "Что будет, если математику сдам на 15 баллов хуже?")

    assert texts(state)[-1] == ("assistant", "Если математика станет 65, разрыв с проходным изменится.")
    assert [s.score for s in agent_world.profile.scores] == [80, 80, 80]


# --- news of the person -------------------------------------------------------------------------------


async def test_news_about_time_is_recorded_as_an_event_from_the_person(
    client: Client, schoolgirl: uuid.UUID, agent_world: Neighbours, use_model: UseModel
) -> None:
    await accepted_plan(client)
    recorded_before = len(agent_world.events.recorded)
    use_model(
        answer(intent="news"),
        call("record_news", type="time_changed", summary="Теперь есть 6 часов в неделю", hours_per_week=6),
        say("Записал."),
        answer(message="Записал: теперь у тебя 6 часов в неделю. Если это меняет план, пришлю новую версию."),
    )

    state = await ask(client, "У меня теперь только 6 часов в неделю")

    assert texts(state)[-1] == (
        "assistant",
        "Записал: теперь у тебя 6 часов в неделю. Если это меняет план, пришлю новую версию.",
    )
    events = agent_world.events.recorded[recorded_before:]
    assert [(e["type"], e["origin"], e["user_id"]) for e in events] == [("time_changed", "user", schoolgirl)]
    assert events[0]["payload"] == {
        "summary": "Теперь есть 6 часов в неделю",
        "text": "У меня теперь только 6 часов в неделю",
        "via": "chat",
        "hours_per_week": 6,
    }
    run = (await client.get(f"/api/agent/runs/{state['messages'][-1]['run_id']}")).json()
    assert run["completed_stages"] == ["understand", "check", "explain"]
    # The plan itself is not touched by the dialog: a rebuild comes from the event.
    assert (await client.get("/api/planning/plan")).json()["proposed"] == []


async def test_news_the_model_did_not_record_is_kept_as_the_person_wrote_it(
    client: Client, schoolgirl: uuid.UUID, agent_world: Neighbours, use_model: UseModel
) -> None:
    await accepted_plan(client)
    recorded_before = len(agent_world.events.recorded)
    use_model(answer(intent="news"), say("Понял."), answer(message="Записал, что тебе интересна аналитика данных."))

    state = await ask(client, "Мне стала интересна аналитика данных")

    events = agent_world.events.recorded[recorded_before:]
    assert [(e["type"], e["payload"]) for e in events] == [
        (
            "profile_changed",
            {
                "summary": "Мне стала интересна аналитика данных",
                "text": "Мне стала интересна аналитика данных",
                "via": "chat",
            },
        )
    ]
    assert texts(state)[-1] == ("assistant", "Записал, что тебе интересна аналитика данных.")


async def test_news_is_not_recorded_when_the_run_fails(
    client: Client, schoolgirl: uuid.UUID, agent_world: Neighbours, use_model: UseModel
) -> None:
    await accepted_plan(client)
    recorded_before = len(agent_world.events.recorded)
    use_model(
        answer(intent="news"),
        call("record_news", type="profile_changed", summary="Интересна аналитика данных"),
        say("Записал."),
        say("не JSON"),
        say("снова не JSON"),
    )

    state = await ask(client, "Мне стала интересна аналитика данных")

    # A run either gives out everything or nothing: the person is not told "recorded" about a lost event.
    assert agent_world.events.recorded[recorded_before:] == []
    assert texts(state)[-1] == ("assistant", ANSWER_UNAVAILABLE)


async def test_news_with_unusable_details_is_sent_back_to_the_model(
    client: Client, schoolgirl: uuid.UUID, agent_world: Neighbours, use_model: UseModel, db_session: AsyncSession
) -> None:
    await accepted_plan(client)
    recorded_before = len(agent_world.events.recorded)
    use_model(
        answer(intent="news"),
        call("record_news", type="time_changed", summary="Стало меньше времени"),
        call("record_news", type="exam_score_changed", summary="Пробник по математике", subject="math", score=140),
        call("record_news", type="exam_score_changed", summary="Пробник по математике: 74", subject="math", score=74),
        say("Записал."),
        answer(message="Записал результат пробника по математике: 74."),
    )

    state = await ask(client, "Написал пробник по математике на 74")

    run_id = state["messages"][-1]["run_id"]
    errors = [r.error for r in await steps_of(db_session, run_id) if r.tool == "record_news"]
    assert errors == [
        "Для time_changed нужно hours_per_week: сколько часов в неделю теперь есть",
        "Для exam_score_changed нужны subject и score от 0 до 100",
        None,
    ]
    events = agent_world.events.recorded[recorded_before:]
    assert [(e["type"], e["payload"]["subject"], e["payload"]["score"]) for e in events] == [
        ("exam_score_changed", "math", 74)
    ]


# --- change requests ----------------------------------------------------------------------------------


async def test_change_request_becomes_a_proposal_the_person_confirms(
    client: Client, schoolgirl: uuid.UUID, use_model: UseModel, db_session: AsyncSession
) -> None:
    accepted = await accepted_plan(client)
    assert "olymp_itmo" in by_title(accepted)
    use_model(
        calls("get_plan"),
        answer(intent="change"),
        call("propose_version", strategy="combined", exclude_opportunity_ids=[str(uid("olymp_itmo"))]),
        say("Собрал маршрут без олимпиады ИТМО."),
        answer(
            message="Убрал олимпиаду ИТМО. Посмотри новую версию и подтверди, если всё так.",
            summary="Без олимпиады ИТМО",
            risk="Для одной из программ остаётся только путь через экзамены",
        ),
    )

    state = await ask(client, "Убери олимпиаду ИТМО из плана")

    reply = state["messages"][-1]
    assert reply["content"] == "Убрал олимпиаду ИТМО. Посмотри новую версию и подтверди, если всё так."
    proposal = (await client.get(f"/api/planning/plan/versions/{reply['proposal_version_id']}")).json()
    assert (proposal["status"], proposal["strategy"], proposal["based_on_number"]) == ("proposed", "combined", 1)
    assert proposal["summary"] == "Без олимпиады ИТМО"
    assert proposal["metrics"]["risk"] == "Для одной из программ остаётся только путь через экзамены"
    assert "olymp_itmo" not in by_title(proposal)
    stored = await db_session.get(PlanVersionModel, uuid.UUID(proposal["id"]))
    assert stored is not None
    assert str(stored.agent_run_id) == reply["run_id"]
    # Nothing changes until the person confirms.
    plan = (await client.get("/api/planning/plan")).json()
    assert plan["accepted"]["number"] == 1
    run = (await client.get(f"/api/agent/runs/{reply['run_id']}")).json()
    assert run["completed_stages"] == ["understand", "assemble", "explain"]
    assert run["proposal_version_ids"] == [proposal["id"]]

    confirmed = await accept(client, proposal, based_on_number=1)
    assert (confirmed["status"], confirmed["number"]) == ("accepted", 2)


async def test_change_request_leaves_other_proposals_waiting(
    client: Client, schoolgirl: uuid.UUID, use_model: UseModel, db_session: AsyncSession
) -> None:
    await accepted_plan(client, "exams")
    waiting = (await propose(client, strategies=["olympiads"]))["versions"][0]
    use_model(
        answer(intent="change"),
        call("propose_version", strategy="combined"),
        say("Собрал."),
        answer(message="Добавил олимпиады к экзаменам. Подтверди, если подходит."),
    )

    await ask(client, "Добавь олимпиады к плану")

    statuses = {v.number: v.status for v in await db_session.scalars(select(PlanVersionModel))}
    assert statuses == {1: "accepted", waiting["number"]: "proposed", waiting["number"] + 1: "proposed"}


async def test_person_can_ask_for_other_hours_in_the_dialog(
    client: Client, schoolgirl: uuid.UUID, agent_world: Neighbours, use_model: UseModel
) -> None:
    await accepted_plan(client, "exams")
    agent_world.profile.onboard(schoolgirl, hours=6)
    use_model(
        answer(intent="change"),
        call("propose_version", strategy="combined", hours_per_week=14),
        say("Собрал."),
        answer(message="С 14 часами в неделю помещаются и экзамены, и олимпиады. Подтверди новую версию."),
    )

    state = await ask(client, "Собери комбинированный маршрут на 14 часов в неделю")

    proposal_id = state["messages"][-1]["proposal_version_id"]
    proposal = (await client.get(f"/api/planning/plan/versions/{proposal_id}")).json()
    assert proposal["metrics"]["hours_per_week_capacity"] == 14


async def test_change_that_fails_the_check_twice_is_refused_and_the_plan_stays(
    client: Client, schoolgirl: uuid.UUID, agent_world: Neighbours, use_model: UseModel, db_session: AsyncSession
) -> None:
    await accepted_plan(client, "exams")
    agent_world.profile.onboard(schoolgirl, hours=6)
    use_model(
        answer(intent="change"),
        call("propose_version", strategy="combined"),
        call("propose_version", strategy="combined"),
    )

    state = await ask(client, "Добавь олимпиады к плану")

    assert state["messages"][-1]["content"].startswith(
        "Маршрут не прошёл проверку, поэтому я его не показываю. Прежний план остаётся в силе. "
        "Он не помещается в твои часы."
    )
    assert state["messages"][-1]["proposal_version_id"] is None
    assert {v.number: v.status for v in await db_session.scalars(select(PlanVersionModel))} == {1: "accepted"}


async def test_change_without_a_goal_asks_for_the_goal(
    client: Client, schoolgirl: uuid.UUID, use_model: UseModel
) -> None:
    use_model(answer(intent="change"))

    state = await ask(client, "Убери из плана олимпиаду")

    assert texts(state)[-1] == ("assistant", "У тебя пока нет цели. Выбери её, и я построю маршрут")


# --- refusals and questions ---------------------------------------------------------------------------


async def test_off_topic_message_gets_the_fixed_refusal_and_no_further_model_calls(
    client: Client, schoolgirl: uuid.UUID, use_model: UseModel, db_session: AsyncSession
) -> None:
    model = use_model(answer(intent="off_topic"))

    state = await ask(client, "Напиши за меня сочинение по литературе")

    assert texts(state)[-1] == (
        "assistant",
        "Я помогаю только с маршрутом к цели: планом, шагами, сроками и поступлением. На другие темы не отвечаю.",
    )
    assert len(model.asked) == 1
    run_id = state["messages"][-1]["run_id"]
    assert await tool_calls(db_session, run_id) == []
    run = (await client.get(f"/api/agent/runs/{run_id}")).json()
    assert (run["status"], run["completed_stages"]) == ("succeeded", ["understand"])


async def test_ambiguous_university_name_is_asked_about(
    client: Client, schoolgirl: uuid.UUID, use_model: UseModel
) -> None:
    def clarify(conversation: Conversation) -> ModelReply:
        found = conversation.result("find_organizations")
        assert found["ask_the_person"] is True
        names = " или ".join(o["name"] for o in found["organizations"])
        return answer(intent="clarify", question=f"Какой политех ты имеешь в виду: {names}?")

    use_model(call("find_organizations", name="политех"), clarify)

    state = await ask(client, "Хочу добавить политех")

    assert texts(state)[-1] == ("assistant", "Какой политех ты имеешь в виду: СПбПУ или Московский политех?")


async def test_unknown_kind_of_message_fails_the_run_honestly(
    client: Client, schoolgirl: uuid.UUID, use_model: UseModel
) -> None:
    use_model(answer(intent="small_talk"))

    state = await ask(client, "Привет")

    assert texts(state)[-1] == ("assistant", ANSWER_UNAVAILABLE)


async def test_unavailable_model_answers_with_the_honest_line(
    client: Client, schoolgirl: uuid.UUID, use_model: UseModel
) -> None:
    use_model(unavailable)

    state = await ask(client, "Почему так много часов?")

    assert texts(state) == [("user", "Почему так много часов?"), ("assistant", ANSWER_UNAVAILABLE)]
    run = (await client.get(f"/api/agent/runs/{state['messages'][-1]['run_id']}")).json()
    assert (run["status"], run["error"]) == ("failed", "model_unavailable")


async def test_empty_and_too_long_messages_are_not_accepted(client: Client, schoolgirl: uuid.UUID) -> None:
    empty = await client.post("/api/agent/chat", json={"content": "   "})
    long = await client.post("/api/agent/chat", json={"content": "я" * 2001})

    assert (empty.status_code, empty.json()["code"]) == (422, "empty_message")
    assert (long.status_code, long.json()["code"]) == (422, "message_too_long")
    assert (await client.get("/api/agent/chat")).json() == {"messages": [], "active_run": None}


async def test_dialog_is_private(
    client: Client, schoolgirl: uuid.UUID, agent_world: Neighbours, use_model: UseModel
) -> None:
    use_model(answer(intent="off_topic"))
    mine = await ask(client, "Привет")
    run_id = mine["messages"][-1]["run_id"]

    await client.post("/api/accounts/logout")
    assert (await client.get("/api/agent/chat")).status_code == 401
    await sign_in_as_someone_else(client, agent_world)

    assert (await client.get("/api/agent/chat")).json()["messages"] == []
    assert (await client.get(f"/api/agent/runs/{run_id}")).status_code == 404
