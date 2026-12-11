import uuid
from collections.abc import Awaitable, Callable

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from tests.accompaniment.fakes import FakeGateway, FakePlanning
from tests.profile.fakes import Client
from tnavigator.modules.accompaniment.infrastructure import tasks
from tnavigator.modules.accounts import interface as accounts

CHAT_ID = 5_000_000_001

type LinkTelegram = Callable[..., Awaitable[None]]


@pytest.fixture
def fake_planning(monkeypatch: pytest.MonkeyPatch) -> FakePlanning:
    fake = FakePlanning()
    fake.install(monkeypatch)
    return fake


@pytest.fixture
def gateway(monkeypatch: pytest.MonkeyPatch) -> FakeGateway:
    """Background tasks send through this instead of Telegram."""
    fake = FakeGateway()
    monkeypatch.setattr(tasks, "get_gateway", lambda: fake)
    return fake


@pytest.fixture
def link_telegram(client: Client, db_session: AsyncSession) -> LinkTelegram:
    """Links the signed-in person's account to a chat the way the bot does it."""

    async def link(chat_id: int = CHAT_ID) -> None:
        code = (await client.post("/api/accounts/telegram/link-code")).json()["code"]
        await accounts.link_telegram(db_session, code=code, chat_id=chat_id)
        await db_session.commit()

    return link


@pytest.fixture
def no_quiet_hours(client: Client) -> Callable[[], Awaitable[None]]:
    async def turn_off() -> None:
        response = await client.put(
            "/api/accompaniment/notification-settings",
            json={"deadline_reminders": True, "weekly_digest": True, "quiet_hours": None},
        )
        assert response.status_code == 200

    return turn_off


def new_id() -> uuid.UUID:
    return uuid.uuid4()
