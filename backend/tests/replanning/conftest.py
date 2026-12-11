"""Events on a real plan: planning is real, its neighbours (catalog, profile) are the hand-built ones.

The fixtures come from the planning and accompaniment tests, so that an event can be followed from
the table it is recorded in to the plan version, the impact row and the message in Telegram.
"""

import uuid
from collections.abc import Awaitable, Callable
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from tests.accompaniment.conftest import fake_planning, gateway, link_telegram, no_quiet_hours
from tests.accompaniment.fakes import FakeGateway
from tests.planning.conftest import (
    Client,
    accept,
    by_title,
    create_university_goal,
    neighbours,
    propose,
    schoolgirl,
    set_today,
    student,
)
from tnavigator.modules.accompaniment.infrastructure import tasks
from tnavigator.modules.accompaniment.infrastructure.models import (
    EventImpactModel,
    EventModel,
    NotificationModel,
)
from tnavigator.modules.planning.infrastructure.models import PlanModel

__all__ = [
    "fake_planning",
    "gateway",
    "link_telegram",
    "neighbours",
    "no_quiet_hours",
    "schoolgirl",
    "set_today",
    "student",
    "telegram_chat",
]

type Chat = Callable[[], Awaitable[FakeGateway]]


@pytest.fixture
def telegram_chat(gateway: FakeGateway, link_telegram: Any, no_quiet_hours: Any) -> Chat:
    """Links the signed-in person's Telegram with no quiet hours and gives what the bot sends there."""

    async def connect() -> FakeGateway:
        await link_telegram()
        await no_quiet_hours()
        return gateway

    return connect


type Steps = dict[str, dict[str, Any]]


async def accepted_plan(client: Client, session: AsyncSession, strategy: str = "combined") -> tuple[uuid.UUID, Steps]:
    """The signed-in person gets a university goal and accepts a route. Returns the plan id and its steps by title."""
    await create_university_goal(client)
    version = (await propose(client, strategies=[strategy]))["versions"][0]
    await accept(client, version)
    goal_id = uuid.UUID(version["goal_id"])
    plan_id = await session.scalar(select(PlanModel.id).where(PlanModel.goal_id == goal_id))
    assert plan_id is not None
    return plan_id, by_title(version)


async def mark(client: Client, step: dict[str, Any], status: str) -> None:
    response = await client.post(f"/api/planning/steps/{step['id']}/status", json={"status": status})
    assert response.status_code == 200, response.text


async def process(event_id: uuid.UUID) -> bool:
    """Runs the worker's task for one event, the way the queue does."""
    result = await (await tasks.process_event.kiq(str(event_id))).wait_result(timeout=10)
    assert not result.is_err, result.error
    return bool(result.return_value)


async def process_pending(session: AsyncSession) -> list[uuid.UUID]:
    """Processes every event that still waits, oldest first. Returns their ids."""
    await session.rollback()
    ids = list(
        await session.scalars(
            select(EventModel.id).where(EventModel.processed_at.is_(None)).order_by(EventModel.created_at)
        )
    )
    for event_id in ids:
        await process(event_id)
    return ids


async def impacts(session: AsyncSession) -> list[EventImpactModel]:
    await session.rollback()
    return list(await session.scalars(select(EventImpactModel).order_by(EventImpactModel.created_at)))


async def notices(session: AsyncSession) -> list[NotificationModel]:
    await session.rollback()
    return list(await session.scalars(select(NotificationModel).where(NotificationModel.kind == "change")))


async def plan_versions(client: Client) -> dict[int, str]:
    return {v["number"]: v["status"] for v in (await client.get("/api/planning/plan/versions")).json()}
