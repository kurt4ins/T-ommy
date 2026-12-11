"""The agent on a real database and the real planning module, with a scripted model in place of the real one.

The catalog, the profile and the events are the hand-built ones of the planning tests: the agent reads
them through the same public interfaces. One test (``test_end_to_end.py``) runs on the real catalog,
profile and planning instead.
"""

import asyncio
import json
import threading
import uuid
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from tests.planning import world
from tests.planning.conftest import Client, FakeCatalog, Neighbours, neighbours, register
from tnavigator.config import get_settings
from tnavigator.db import get_sessionmaker
from tnavigator.modules.agent.application import clock
from tnavigator.modules.agent.application.ports import ModelReply, ModelUnavailableError, ToolCall, ToolSpec
from tnavigator.modules.agent.domain.values import ACTIVE_STATUSES
from tnavigator.modules.agent.infrastructure import tasks
from tnavigator.modules.agent.infrastructure.models import AgentRunModel, AgentRunStepModel, ChatMessageModel
from tnavigator.modules.catalog import interface as catalog

__all__ = ["Client", "Neighbours", "neighbours", "register"]

type Step = ModelReply | Exception | Callable[["Conversation"], ModelReply]


class Conversation:
    """What the model was sent, with the tool results easy to reach."""

    def __init__(self, messages: Sequence[dict[str, Any]], tools: Sequence[ToolSpec]) -> None:
        self.messages = list(messages)
        self.tools = [tool.name for tool in tools]

    @property
    def last(self) -> str:
        return str(self.messages[-1]["content"])

    def result(self, tool: str) -> dict[str, Any]:
        """The latest result of a tool the model called."""
        names = {
            call["id"]: call["function"]["name"] for message in self.messages for call in message.get("tool_calls", [])
        }
        for message in reversed(self.messages):
            if message["role"] == "tool" and names.get(message["tool_call_id"]) == tool:
                found: dict[str, Any] = json.loads(message["content"])
                return found
        raise AssertionError(f"the model has not called {tool}")


class ScriptedModel:
    """Answers with the prepared replies, one per call, and remembers what it was asked."""

    name = "scripted"

    def __init__(self, *steps: Step, tokens: tuple[int, int] = (100, 20)) -> None:
        self.steps = list(steps)
        self.asked: list[Conversation] = []
        self.tokens = tokens
        self.gate: threading.Event | None = None
        """While it is there and not set, the model does not answer: the run stays in progress.

        The test client runs the application in a thread of its own, hence a thread-safe event.
        """

    async def complete(self, messages: Sequence[dict[str, Any]], tools: Sequence[ToolSpec]) -> ModelReply:
        conversation = Conversation(messages, tools)
        self.asked.append(conversation)
        while self.gate is not None and not self.gate.is_set():
            await asyncio.sleep(0.005)
        if not self.steps:
            raise AssertionError(f"the script is over, but the model was asked again:\n{conversation.last}")
        step = self.steps.pop(0)
        if isinstance(step, Exception):
            raise step
        reply = step(conversation) if callable(step) else step
        return ModelReply(reply.content, reply.tool_calls, *self.tokens)

    def instructions(self) -> list[str]:
        """Every instruction the model got from the graph."""
        seen = [m["content"] for m in self.asked[-1].messages if m["role"] == "user"] if self.asked else []
        return [str(text) for text in seen]


def call(tool: str, /, **arguments: Any) -> ModelReply:
    return ModelReply(None, (ToolCall(f"call_{uuid.uuid4().hex[:8]}", tool, arguments),))


def calls(*names: str) -> ModelReply:
    return ModelReply(None, tuple(ToolCall(f"call_{uuid.uuid4().hex[:8]}", name, {}) for name in names))


def say(text: str) -> ModelReply:
    return ModelReply(text)


def answer(**fields: Any) -> ModelReply:
    return ModelReply(json.dumps(fields, ensure_ascii=False))


unavailable = ModelUnavailableError("the model did not answer: APIConnectionError")


@pytest.fixture
def use_model(monkeypatch: pytest.MonkeyPatch) -> Callable[..., ScriptedModel]:
    """Puts a scripted model where the worker takes the real one."""

    def install(*steps: Step, tokens: tuple[int, int] = (100, 20)) -> ScriptedModel:
        model = ScriptedModel(*steps, tokens=tokens)
        monkeypatch.setattr(tasks, "build_model", lambda: model)
        return model

    return install


async def _search_programs(
    fake: FakeCatalog, text: str | None = None, organization_id: uuid.UUID | None = None, limit: int = 50
) -> list[catalog.Program]:
    found = [program for program, _, _ in fake.programs.values()]
    if text:
        found = [p for p in found if text.lower() in f"{p.name} {p.organization_name}".lower()]
    if organization_id:
        found = [p for p in found if p.organization_id == organization_id]
    return found[:limit]


@pytest.fixture
def agent_world(neighbours: Neighbours, monkeypatch: pytest.MonkeyPatch) -> Neighbours:
    """The planning tests' world plus the catalog functions only the agent uses, and the same "today"."""
    fake = neighbours.catalog

    async def search_programs(_: AsyncSession, **kwargs: Any) -> list[catalog.Program]:
        return await _search_programs(fake, **kwargs)

    async def find_organizations(_: AsyncSession, name: str) -> list[catalog.Organization]:
        university = catalog.OrganizationKind.UNIVERSITY
        known = {
            "вышка": [catalog.Organization(world.HSE, "НИУ ВШЭ", university, None, ("вышка",))],
            "политех": [
                catalog.Organization(world.uid("spbpu"), "СПбПУ", university, None, ("политех",)),
                catalog.Organization(world.uid("mospolytech"), "Московский политех", university, None, ("политех",)),
            ],
        }  # fmt: skip
        return known.get(name.lower(), [])

    async def get_feed(_: AsyncSession, **kwargs: Any) -> list[catalog.Opportunity]:
        excluded = set(kwargs.get("exclude_ids") or ())
        return [o for o in fake.opportunities.values() if o.id not in excluded][: kwargs.get("limit", 20)]

    monkeypatch.setattr(catalog, "search_programs", search_programs)
    monkeypatch.setattr(catalog, "find_organizations", find_organizations)
    monkeypatch.setattr(catalog, "get_feed", get_feed)
    monkeypatch.setattr(clock, "today", lambda: world.TODAY)
    monkeypatch.setattr(clock, "now", lambda: datetime(2026, 12, 14, 9, 0, tzinfo=UTC))
    return neighbours


@pytest.fixture
async def schoolgirl(client: Client, agent_world: Neighbours) -> uuid.UUID:
    """A signed-in tenth-grader with 14 hours a week who has finished the onboarding."""
    user_id = await register(client)
    agent_world.profile.onboard(user_id, hours=14)
    return user_id


@pytest.fixture
async def student(client: Client, agent_world: Neighbours) -> uuid.UUID:
    """A signed-in third-year college student with 10 hours a week."""
    user_id = await register(client)
    agent_world.profile.onboard(user_id, track="spo", grade=3, hours=10)
    return user_id


@pytest.fixture
def settings(monkeypatch: pytest.MonkeyPatch) -> Callable[..., None]:
    """Changes settings of the agent for one test."""

    def change(**values: Any) -> None:
        for name, value in values.items():
            monkeypatch.setattr(get_settings(), name, value)

    return change


async def finished(run_id: uuid.UUID | str, timeout: float = 15) -> AgentRunModel:
    """Waits until the worker has closed the run."""
    deadline = asyncio.get_running_loop().time() + timeout
    while True:
        async with get_sessionmaker()() as session:
            run = await session.get(AgentRunModel, uuid.UUID(str(run_id)))
        if run is not None and run.status not in ACTIVE_STATUSES:
            return run
        if asyncio.get_running_loop().time() > deadline:
            raise AssertionError(f"run {run_id} is still {run.status if run else 'missing'}")
        await asyncio.sleep(0.02)


async def steps_of(session: AsyncSession, run_id: uuid.UUID | str) -> list[AgentRunStepModel]:
    rows = await session.scalars(
        select(AgentRunStepModel)
        .where(AgentRunStepModel.run_id == uuid.UUID(str(run_id)))
        .order_by(AgentRunStepModel.seq)
    )
    return list(rows)


async def tool_calls(session: AsyncSession, run_id: uuid.UUID | str) -> list[tuple[str, str]]:
    """(stage, tool) of every tool the run called, the model's own calls left out."""
    return [
        (row.stage, row.tool)
        for row in await steps_of(session, run_id)
        if row.tool and row.tool not in ("model", "grounding_check")
    ]


async def messages_of(session: AsyncSession, user_id: uuid.UUID) -> list[tuple[str, str]]:
    rows = await session.scalars(
        select(ChatMessageModel).where(ChatMessageModel.user_id == user_id).order_by(ChatMessageModel.created_at)
    )
    return [(row.role, row.content) for row in rows]


async def start(client: Client, trigger: str = "build") -> str:
    response = await client.post("/api/agent/runs", json={"trigger": trigger})
    assert response.status_code == 201, response.text
    run_id: str = response.json()["id"]
    return run_id


async def run_view(client: Client, run_id: str) -> dict[str, Any]:
    await finished(run_id)
    response = await client.get(f"/api/agent/runs/{run_id}")
    assert response.status_code == 200, response.text
    view: dict[str, Any] = response.json()
    return view


async def ask(client: Client, content: str) -> dict[str, Any]:
    """Sends a message to the dialog, waits for the run and returns the dialog as the panel reads it."""
    sent = await client.post("/api/agent/chat", json={"content": content})
    assert sent.status_code == 201, sent.text
    await finished(sent.json()["active_run"]["id"])
    state: dict[str, Any] = (await client.get("/api/agent/chat")).json()
    return state


BUILD_SCRIPT: tuple[Step, ...] = (
    calls("get_profile", "get_goal"),
    say("Десятиклассница, цель: поступить на программную инженерию."),
    call("search_opportunities", kinds=["olympiad", "course"]),
    say("Нашёл курсы и олимпиады."),
    calls("get_admission"),
    say("Баллов пока нет, разрыв неизвестен."),
    calls("propose_strategies"),
    say("Маршруты собраны."),
    calls("compare_strategies"),
    say("Сравнил маршруты."),
)
"""A build up to the last stage: the explanation is added by each test."""


def explain_routes(conversation: Conversation) -> ModelReply:
    """An explanation that quotes only what ``compare_strategies`` returned."""
    routes = conversation.result("compare_strategies")["routes"]
    return answer(
        message="Собрал маршруты: "
        + "; ".join(f"«{r['name']}», до {r['hours_per_week']:g} ч в неделю" for r in routes),
        routes=[
            {
                "strategy": r["strategy"],
                "summary": f"{r['name']}: шагов {r['steps_count']}",
                "risk": "Всё зависит от результата олимпиады" if r["strategy"] == "olympiads" else "Нагрузка ровная",
            }
            for r in routes
        ],
    )
