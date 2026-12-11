"""Runs executed the way production does it: in a worker process that never imported the application.

The other tests run tasks inside the process of the application, where every module's tables are
already loaded. A worker starts from ``tnavigator.worker`` alone, so these tests start a clean
interpreter, import only that file and run the task there, without a language model.
"""

import asyncio
import os
import subprocess
import sys
import uuid
from typing import Any

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from tests.agent.conftest import Client, Neighbours, messages_of
from tests.conftest import BACKEND_DIR
from tests.planning.conftest import accept, create_university_goal, propose
from tests.planning.world import uid
from tnavigator.modules.agent import interface as agent
from tnavigator.modules.agent.application import runs
from tnavigator.modules.agent.infrastructure.models import AgentRunModel
from tnavigator.modules.profile import interface as profile

IN_WORKER = """
import asyncio, sys
import tnavigator.worker  # the only import a worker makes: `taskiq worker tnavigator.worker:broker`
from tnavigator.db import get_engine
from tnavigator.modules.agent.infrastructure import tasks

async def main() -> None:
    task = getattr(tasks, sys.argv[1])
    print("RESULT", await task(*sys.argv[2:]))
    await get_engine().dispose()

asyncio.run(main())
"""

ROUTE_UNAVAILABLE = "Сейчас не удалось подготовить маршрут. Каталог и сохранённый план доступны"
ANSWER_UNAVAILABLE = "Сейчас не удалось подготовить ответ. Каталог и сохранённый план доступны"


async def in_worker(task: str, *args: str) -> str:
    """Runs a task of the agent in a fresh interpreter and returns what it returned."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("TNAV_LLM_")}

    def run() -> subprocess.CompletedProcess[str]:
        return subprocess.run(  # noqa: S603
            [sys.executable, "-c", IN_WORKER, task, *args],
            cwd=BACKEND_DIR,
            env=env,
            capture_output=True,
            text=True,
            check=False,
            timeout=60,
        )

    done = await asyncio.to_thread(run)
    assert done.returncode == 0, done.stderr[-3000:]
    return next(line for line in done.stdout.splitlines() if line.startswith("RESULT ")).removeprefix("RESULT ")


@pytest.fixture
def held_runs(monkeypatch: pytest.MonkeyPatch) -> None:
    """Runs stay queued instead of being executed inside the process of the tests."""

    async def hold(_: uuid.UUID) -> None:
        return None

    monkeypatch.setattr(runs, "_dispatch", hold)


async def view(client: Client, run_id: str) -> dict[str, Any]:
    found: dict[str, Any] = (await client.get(f"/api/agent/runs/{run_id}")).json()
    return found


def test_worker_process_knows_every_table() -> None:
    """A foreign key to a table of a module the worker did not load breaks the first write of that row."""
    check = (
        "import tnavigator.worker\n"
        "from sqlalchemy.orm import configure_mappers\n"
        "from tnavigator.db import Base\n"
        "configure_mappers()\n"
        "for table in Base.metadata.tables.values():\n"
        "    for key in table.foreign_keys:\n"
        "        key.column\n"
        "print(len(Base.metadata.tables))\n"
    )
    done = subprocess.run(  # noqa: S603
        [sys.executable, "-c", check], cwd=BACKEND_DIR, capture_output=True, text=True, check=False, timeout=60
    )

    assert done.returncode == 0, done.stderr[-3000:]
    from tnavigator.models import Base  # noqa: PLC0415

    assert int(done.stdout.strip()) == len(Base.metadata.tables)


async def test_chat_run_without_a_model_is_answered_honestly_in_the_worker(
    client: Client, schoolgirl: uuid.UUID, held_runs: None, db_session: AsyncSession
) -> None:
    await create_university_goal(client)
    sent = await client.post("/api/agent/chat", json={"content": "Почему так?"})
    assert sent.status_code == 201, sent.text
    run_id = sent.json()["active_run"]["id"]

    assert await in_worker("execute_run", run_id) == "failed"

    run = await view(client, run_id)
    assert (run["status"], run["error"], run["message"]) == ("failed", "model_unavailable", ANSWER_UNAVAILABLE)
    assert await messages_of(db_session, schoolgirl) == [("user", "Почему так?"), ("assistant", ANSWER_UNAVAILABLE)]
    # The person is not locked out: the next message is accepted.
    assert (await client.post("/api/agent/chat", json={"content": "А теперь?"})).status_code == 201


async def test_build_and_exploration_runs_without_a_model_end_in_the_worker(
    client: Client, schoolgirl: uuid.UUID, held_runs: None, db_session: AsyncSession
) -> None:
    started = await client.post("/api/agent/exploration")
    assert started.status_code == 201, started.text
    exploration = started.json()["id"]
    assert await in_worker("execute_run", exploration) == "failed"
    assert (await view(client, exploration))["message"] == ROUTE_UNAVAILABLE

    build = (await client.post("/api/agent/runs", json={"trigger": "build"})).json()["id"]
    assert await in_worker("execute_run", build) == "failed"

    run = await view(client, build)
    assert (run["status"], run["error"], run["message"]) == ("failed", "model_unavailable", ROUTE_UNAVAILABLE)
    # A failed build is told on the route screen through the run; the dialog gets no message.
    assert await messages_of(db_session, schoolgirl) == []


async def test_suggestion_run_without_a_model_ends_in_the_worker(
    client: Client, schoolgirl: uuid.UUID, agent_world: Neighbours, held_runs: None
) -> None:
    liked = ("olymp_itmo", "olymp_vp_qualifying", "course_algorithms", "course_informatics", "course_math")
    agent_world.profile.reactions = {uid(name): profile.Reaction.LIKE for name in liked}
    run_id = (await client.post("/api/agent/runs", json={"trigger": "suggest_goals"})).json()["id"]

    assert await in_worker("execute_run", run_id) == "failed"

    run = await view(client, run_id)
    assert (run["status"], run["error"]) == ("failed", "model_unavailable")
    assert run["message"] == "Сейчас не удалось подобрать цели. Каталог и лента доступны, цель можно выбрать самому"
    assert (await client.get("/api/agent/goal-suggestions")).json()["suggested_goals"] == []


async def test_replan_run_without_a_model_ends_in_the_worker(
    client: Client, schoolgirl: uuid.UUID, held_runs: None, db_session: AsyncSession
) -> None:
    await create_university_goal(client)
    await accept(client, (await propose(client, strategies=["combined"]))["versions"][0])
    run_id = await agent.start_run(
        db_session, user_id=schoolgirl, trigger=agent.RunTrigger.REPLAN, trigger_event_id=uuid.uuid4()
    )
    await db_session.commit()

    assert await in_worker("execute_run", str(run_id)) == "failed"

    run = await view(client, str(run_id))
    assert (run["status"], run["error"], run["message"]) == ("failed", "model_unavailable", ROUTE_UNAVAILABLE)


async def test_lost_run_is_closed_by_the_worker(
    client: Client, schoolgirl: uuid.UUID, held_runs: None, db_session: AsyncSession
) -> None:
    sent = await client.post("/api/agent/chat", json={"content": "Почему так?"})
    run_id = uuid.UUID(sent.json()["active_run"]["id"])
    run = await db_session.get(AgentRunModel, run_id)
    assert run is not None
    run.created_at = run.created_at.replace(year=run.created_at.year - 1)
    await db_session.commit()

    assert await in_worker("fail_stale_runs") == "1"

    assert await messages_of(db_session, schoolgirl) == [("user", "Почему так?"), ("assistant", ANSWER_UNAVAILABLE)]
