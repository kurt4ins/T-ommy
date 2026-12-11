"""The three acceptance scenarios of the specification, end to end.

Everything is real: the application over HTTP, PostgreSQL, the planner, the event path, the aiogram
dispatcher of the bot. Two things are replaced. Telegram's HTTP transport is a recorder, so no
message leaves the process. The calendar is fixed on 1 September 2026, the day the data is laid out
for. The catalog is the hand-verified data set plus the synthetic supplement of ``evaluation``:
the verified one alone has two universities and no internships, which is not enough for the scenarios.

Steps that need the agent (three routes explained in words, goals suggested from the feed) are not
here: the agent module is a stub in this branch. ``test_no_goal.py`` skips the one step that cannot
be done without it and says so.
"""

import uuid
from collections.abc import AsyncIterator
from datetime import UTC, date, datetime, time
from typing import Any

import pytest
from litestar import Litestar
from litestar.testing import AsyncTestClient

from evaluation import world
from evaluation.dataset import CatalogMode, GoalSpec, PersonSpec
from evaluation.world import CatalogIndex, Person
from tests.accompaniment.conftest import CHAT_ID
from tests.accompaniment.fakes import EditMessageText, SendMessage
from tests.accompaniment.test_bot import Telegram
from tnavigator.db import session_scope
from tnavigator.modules.accompaniment.application import reminders
from tnavigator.modules.accompaniment.infrastructure import repository, tasks
from tnavigator.modules.accompaniment.infrastructure.telegram import AiogramGateway

__all__ = ["CHAT_ID", "Chat", "at_noon", "catalog_index", "chat", "link_telegram", "make_person", "worker_runs"]


@pytest.fixture
async def catalog_index() -> AsyncIterator[CatalogIndex]:
    with world.frozen_today(world.TODAY):
        yield await world.load_catalog(CatalogMode.EXTENDED)


class Chat(Telegram):
    """The person's Telegram: what the bot wrote there, and taps on the buttons under its messages."""

    gateway: AiogramGateway

    @property
    def last(self) -> SendMessage:
        return self.session.of_type(SendMessage)[-1]

    @property
    def last_edit(self) -> EditMessageText:
        return self.edits[-1]

    def button(self, message: SendMessage | EditMessageText, label: str) -> str:
        rows = getattr(message.reply_markup, "inline_keyboard", None) or []
        found = [str(button.callback_data) for row in rows for button in row if button.text == label]
        assert found, f"No button {label!r} under: {message.text}"
        return found[0]


@pytest.fixture
def chat(monkeypatch: pytest.MonkeyPatch) -> Chat:
    """The bot's answers and the worker's reminders both arrive here."""
    telegram = Chat()
    telegram.gateway = AiogramGateway(telegram.bot)
    monkeypatch.setattr(tasks, "get_gateway", lambda: telegram.gateway)
    return telegram


def make_person(client: AsyncTestClient[Litestar], index: CatalogIndex, **spec: Any) -> Person:
    goal = spec.pop("goal", None) or GoalSpec(type="exploration", title="Пока без цели")
    return Person(client, PersonSpec(about="", catalog=CatalogMode.EXTENDED, goal=goal, **spec), index)


def at_noon(day: date) -> datetime:
    return datetime.combine(day, time(9, 0), tzinfo=UTC)


async def link_telegram(person: Person, chat: Chat) -> None:
    """The person takes a one-time code on the site and sends it to the bot."""
    code = (await person.call("POST", "/api/accounts/telegram/link-code"))["code"]
    await chat.write(f"/start {code}")
    await person.call(
        "PUT",
        "/api/accompaniment/notification-settings",
        json={"deadline_reminders": True, "weekly_digest": False, "quiet_hours": None},
    )


async def worker_runs(chat: Chat, user_id: uuid.UUID, now: datetime) -> int:
    """What the worker does on its schedule at the moment ``now``: events, then reminders, then delivery."""
    world.set_today(now.date())
    if await world.drain_events():
        # A change notice goes out right after its event, on the real clock: the event's time is the database's.
        await tasks._deliver_due()
    async with session_scope() as session:
        await reminders.plan_user_reminders(session, user_id, now)
    async with session_scope() as session:
        due = await repository.list_due_notification_ids(session, now, limit=100)
    sent = 0
    for notification_id in due:
        async with session_scope() as session:
            sent += await reminders.deliver(session, notification_id, chat.gateway, now) is reminders.Delivery.SENT
    return sent
