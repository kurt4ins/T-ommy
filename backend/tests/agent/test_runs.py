"""Starting and reading runs: the queue, the person's limits, what happens to a lost run."""

import threading
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from tests.agent.conftest import (
    BUILD_SCRIPT,
    Client,
    Neighbours,
    ScriptedModel,
    answer,
    explain_routes,
    finished,
    messages_of,
    run_view,
    start,
)
from tests.planning.conftest import create_university_goal, sign_in_as_someone_else
from tnavigator.modules.agent import interface as agent
from tnavigator.modules.agent.infrastructure import tasks
from tnavigator.modules.agent.infrastructure.models import AgentRunModel, ChatMessageModel

type UseModel = Callable[..., ScriptedModel]


async def test_person_has_one_run_of_their_own_at_a_time(
    client: Client, schoolgirl: uuid.UUID, use_model: UseModel
) -> None:
    await create_university_goal(client)
    model = use_model(*BUILD_SCRIPT, explain_routes)
    model.gate = threading.Event()

    run_id = await start(client)
    second = await client.post("/api/agent/runs", json={"trigger": "build"})
    message = await client.post("/api/agent/chat", json={"content": "Почему так?"})
    model.gate.set()
    await finished(run_id)

    assert (second.status_code, second.json()["code"]) == (409, "agent_busy")
    assert second.json()["detail"] == "Я ещё работаю над прошлым запросом. Дождись ответа и напиши снова"
    assert (message.status_code, message.json()["code"]) == (409, "agent_busy")
    # The refused message is not left in the dialog without an answer.
    assert [m["role"] for m in (await client.get("/api/agent/chat")).json()["messages"]] == ["assistant"]


async def test_person_has_a_daily_number_of_runs(
    client: Client, schoolgirl: uuid.UUID, use_model: UseModel, settings: Callable[..., None]
) -> None:
    settings(agent_runs_per_day=2)
    for _ in range(2):
        use_model(answer(intent="off_topic"))
        sent = await client.post("/api/agent/chat", json={"content": "Привет"})
        await finished(sent.json()["active_run"]["id"])

    over = await client.post("/api/agent/runs", json={"trigger": "build"})

    assert (over.status_code, over.json()["code"]) == (409, "agent_run_limit")
    assert over.json()["detail"] == "На сегодня запросы к помощнику закончились. Каталог и сохранённый план доступны"


async def test_runs_older_than_a_day_do_not_count(
    client: Client,
    schoolgirl: uuid.UUID,
    use_model: UseModel,
    settings: Callable[..., None],
    db_session: AsyncSession,
) -> None:
    settings(agent_runs_per_day=1)
    use_model(answer(intent="off_topic"))
    sent = await client.post("/api/agent/chat", json={"content": "Привет"})
    await finished(sent.json()["active_run"]["id"])
    await db_session.execute(update(AgentRunModel).values(created_at=datetime.now(UTC) - timedelta(hours=25)))
    await db_session.commit()
    use_model(answer(intent="off_topic"))

    again = await client.post("/api/agent/chat", json={"content": "Привет ещё раз"})

    assert again.status_code == 201
    await finished(again.json()["active_run"]["id"])


async def test_chat_and_replan_runs_are_not_started_bare(client: Client, schoolgirl: uuid.UUID) -> None:
    for trigger in ("chat", "replan"):
        refused = await client.post("/api/agent/runs", json={"trigger": trigger})
        assert (refused.status_code, refused.json()["code"]) == (422, "trigger_not_allowed")


async def test_latest_run_of_a_kind_is_read_for_the_screen(
    client: Client, schoolgirl: uuid.UUID, use_model: UseModel
) -> None:
    await create_university_goal(client)
    assert (await client.get("/api/agent/runs/latest", params={"trigger": "build"})).json() is None
    use_model(*BUILD_SCRIPT, explain_routes)
    run_id = await start(client)
    await run_view(client, run_id)

    latest = (await client.get("/api/agent/runs/latest", params={"trigger": "build"})).json()

    assert (latest["id"], latest["status"]) == (run_id, "succeeded")
    assert (await client.get("/api/agent/runs/latest", params={"trigger": "chat"})).json() is None


async def test_runs_of_other_people_are_not_visible(
    client: Client, schoolgirl: uuid.UUID, agent_world: Neighbours, use_model: UseModel
) -> None:
    await create_university_goal(client)
    use_model(*BUILD_SCRIPT, explain_routes)
    run_id = await start(client)
    await run_view(client, run_id)

    await sign_in_as_someone_else(client, agent_world)

    assert (await client.get(f"/api/agent/runs/{run_id}")).status_code == 404
    assert (await client.get("/api/agent/runs/latest", params={"trigger": "build"})).json() is None
    assert (await client.get(f"/api/agent/runs/{uuid.uuid4()}")).json()["code"] == "agent_run_not_found"


async def test_agent_needs_a_signed_in_person(client: Client) -> None:
    assert (await client.post("/api/agent/runs", json={"trigger": "build"})).status_code == 401
    assert (await client.get("/api/agent/chat")).status_code == 401
    assert (await client.get("/api/agent/goal-suggestions")).status_code == 401


# --- the interface other modules use ------------------------------------------------------------------


async def test_run_started_through_the_interface_is_queued_after_the_callers_commit(
    client: Client, schoolgirl: uuid.UUID, use_model: UseModel, db_session: AsyncSession
) -> None:
    await create_university_goal(client)
    model = use_model(*BUILD_SCRIPT, explain_routes)

    run_id = await agent.start_run(db_session, user_id=schoolgirl, trigger=agent.RunTrigger.BUILD)
    queued = await agent.get_run(db_session, run_id)
    assert queued is not None
    assert (queued.status, queued.current_stage, queued.completed_stages) == ("queued", None, ())
    assert queued.goal_id is not None
    assert model.asked == []
    await db_session.commit()

    done = await finished(run_id)
    assert done.status == "succeeded"
    view = await agent.get_run(db_session, run_id)
    assert view is not None
    assert (view.status, view.trigger, view.user_id) == ("succeeded", agent.RunTrigger.BUILD, schoolgirl)
    assert len(view.proposal_version_ids) == 3
    assert await agent.get_run(db_session, uuid.uuid4()) is None


async def test_run_of_a_rolled_back_transaction_is_never_started(
    client: Client, schoolgirl: uuid.UUID, use_model: UseModel, db_session: AsyncSession
) -> None:
    await create_university_goal(client)
    model = use_model(*BUILD_SCRIPT, explain_routes)

    run_id = await agent.start_run(db_session, user_id=schoolgirl, trigger=agent.RunTrigger.BUILD)
    await db_session.rollback()
    # Another piece of work of the same session commits later: the run that was rolled back must not surface.
    await db_session.execute(select(AgentRunModel))
    await db_session.commit()

    status = await (await tasks.execute_run.kiq(str(run_id))).wait_result(timeout=5)
    assert status.return_value == "skipped"
    assert list(await db_session.scalars(select(AgentRunModel))) == []
    assert model.asked == []


async def test_run_delivered_twice_is_executed_once(
    client: Client, schoolgirl: uuid.UUID, use_model: UseModel, db_session: AsyncSession
) -> None:
    await create_university_goal(client)
    model = use_model(*BUILD_SCRIPT, explain_routes)
    run_id = await start(client)
    await finished(run_id)

    again = await (await tasks.execute_run.kiq(run_id)).wait_result(timeout=5)

    assert again.return_value == "skipped"
    assert model.steps == []
    assert len(await messages_of(db_session, schoolgirl)) == 1


async def test_run_nobody_finished_is_closed_as_lost(
    client: Client, schoolgirl: uuid.UUID, db_session: AsyncSession
) -> None:
    long_ago = datetime.now(UTC) - timedelta(hours=1)
    lost_chat = AgentRunModel(user_id=schoolgirl, trigger="chat", status="running", started_at=long_ago)
    lost_build = AgentRunModel(user_id=schoolgirl, trigger="build", status="queued", created_at=long_ago)
    fresh = AgentRunModel(user_id=schoolgirl, trigger="build", status="queued")
    db_session.add_all([lost_chat, lost_build, fresh])
    await db_session.flush()
    db_session.add(ChatMessageModel(user_id=schoolgirl, role="user", content="Почему так?", run_id=lost_chat.id))
    await db_session.commit()

    closed = await (await tasks.fail_stale_runs.kiq()).wait_result(timeout=5)
    again = await (await tasks.fail_stale_runs.kiq()).wait_result(timeout=5)

    assert (closed.return_value, again.return_value) == (2, 0)
    db_session.expire_all()
    runs = {r.id: (r.status, r.error) for r in await db_session.scalars(select(AgentRunModel))}
    assert runs == {
        lost_chat.id: ("failed", "worker_lost"),
        lost_build.id: ("failed", "worker_lost"),
        fresh.id: ("queued", None),
    }
    # The person who asked in the dialog gets an answer instead of waiting forever.
    assert await messages_of(db_session, schoolgirl) == [
        ("user", "Почему так?"),
        ("assistant", "Сейчас не удалось подготовить ответ. Каталог и сохранённый план доступны"),
    ]
    view = (await client.get(f"/api/agent/runs/{lost_build.id}")).json()
    assert view["message"] == "Сейчас не удалось подготовить маршрут. Каталог и сохранённый план доступны"
    # The fresh one is still waiting for a worker; close it so that it does not outlive the test.
    await db_session.execute(update(AgentRunModel).where(AgentRunModel.id == fresh.id).values(status="failed"))
    await db_session.commit()


def test_tasks_are_registered_for_the_worker() -> None:
    from tnavigator import worker  # noqa: PLC0415

    assert worker.agent_tasks.execute_run.task_name == "agent.execute_run"
    assert worker.agent_tasks.fail_stale_runs.task_name == "agent.fail_stale_runs"
