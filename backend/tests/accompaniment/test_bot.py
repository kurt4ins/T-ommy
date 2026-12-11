"""The Telegram bot: linking by a one-time code and writing the result of a step with buttons.

Updates are fed to the real aiogram dispatcher; its HTTP transport is replaced, so nothing reaches Telegram.
"""

import asyncio
import uuid
from datetime import UTC, date, datetime
from typing import Any

import pytest
from aiogram import Bot, Dispatcher
from aiogram.types import Update
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from tests.accompaniment.conftest import CHAT_ID, LinkTelegram
from tests.accompaniment.fakes import (
    AnswerCallbackQuery,
    EditMessageText,
    FakePlanning,
    FakeTelegramSession,
    SendMessage,
)
from tests.profile.fakes import Client, register
from tnavigator.modules.accompaniment.application.telegram import TelegramDeliveryError
from tnavigator.modules.accompaniment.domain import messages
from tnavigator.modules.accompaniment.domain.messages import BotMessage
from tnavigator.modules.accompaniment.infrastructure.bot import build_dispatcher
from tnavigator.modules.accompaniment.infrastructure.bot import run as run_bot
from tnavigator.modules.accompaniment.infrastructure.models import EventModel
from tnavigator.modules.accompaniment.infrastructure.telegram import AiogramGateway, build_bot
from tnavigator.modules.accounts import interface as accounts
from tnavigator.modules.planning import interface as planning
from tnavigator.modules.profile import interface as profile

DEADLINE = date(2026, 12, 20)


class Telegram:
    """A person's side of the chat: sends messages and taps buttons, and shows what the bot answered."""

    def __init__(self) -> None:
        self.session = FakeTelegramSession()
        self.bot: Bot = build_bot("42:TEST", self.session)
        self.dispatcher: Dispatcher = build_dispatcher()
        self._update_id = 0

    def _chat(self, chat_id: int, kind: str = "private") -> dict[str, Any]:
        return {"id": chat_id, "type": kind}

    def _user(self, chat_id: int) -> dict[str, Any]:
        return {"id": chat_id, "is_bot": False, "first_name": "Маша"}

    async def _feed(self, **content: Any) -> None:
        self._update_id += 1
        await self.dispatcher.feed_update(self.bot, Update.model_validate({"update_id": self._update_id, **content}))

    async def write(self, text: str, chat_id: int = CHAT_ID, chat_type: str = "private") -> None:
        entities = (
            [{"type": "bot_command", "offset": 0, "length": len(text.split(maxsplit=1)[0])}]
            if text.startswith("/")
            else []
        )
        await self._feed(
            message={
                "message_id": self._update_id + 1,
                "date": int(datetime.now(UTC).timestamp()),
                "chat": self._chat(chat_id, chat_type),
                "from": self._user(chat_id),
                "text": text,
                "entities": entities,
            }
        )

    async def tap(self, data: str, chat_id: int = CHAT_ID) -> None:
        await self._feed(
            callback_query={
                "id": str(self._update_id + 1),
                "from": self._user(chat_id),
                "chat_instance": "1",
                "data": data,
                "message": {
                    "message_id": 100,
                    "date": int(datetime.now(UTC).timestamp()),
                    "chat": self._chat(chat_id),
                    "text": "Как всё прошло?",
                },
            }
        )

    @property
    def replies(self) -> list[str]:
        return [str(request.text) for request in self.session.of_type(SendMessage)]

    @property
    def edits(self) -> list[EditMessageText]:
        return self.session.of_type(EditMessageText)

    def buttons(self, request: SendMessage | EditMessageText) -> list[str]:
        markup = request.reply_markup
        rows = getattr(markup, "inline_keyboard", None) or []
        return [str(button.callback_data) for row in rows for button in row]


@pytest.fixture
def telegram() -> Telegram:
    return Telegram()


async def events_of(session: AsyncSession) -> list[EventModel]:
    await session.rollback()
    return list(await session.scalars(select(EventModel).order_by(EventModel.created_at)))


# Linking


async def test_start_with_a_code_links_the_chat(client: Client, db_session: AsyncSession, telegram: Telegram) -> None:
    user_id = await register(client)
    code = (await client.post("/api/accounts/telegram/link-code")).json()["code"]

    await telegram.write(f"/start {code}")

    assert telegram.replies == [messages.LINKED]
    assert await accounts.get_telegram_chat_id(db_session, user_id) == CHAT_ID
    assert (await client.get("/api/accounts/me")).json()["telegram_linked"] is True


async def test_code_cannot_be_used_twice(client: Client, db_session: AsyncSession, telegram: Telegram) -> None:
    await register(client)
    code = (await client.post("/api/accounts/telegram/link-code")).json()["code"]
    await telegram.write(f"/start {code}")

    await telegram.write(f"/start {code}", chat_id=CHAT_ID + 1)

    assert telegram.replies[-1] == messages.LINK_CODE_INVALID
    assert await accounts.find_user_id_by_telegram_chat(db_session, CHAT_ID + 1) is None


async def test_wrong_code_is_explained(telegram: Telegram, db_session: AsyncSession) -> None:
    await telegram.write("/start nonsense")

    assert telegram.replies == [messages.LINK_CODE_INVALID]
    assert await accounts.find_user_id_by_telegram_chat(db_session, CHAT_ID) is None


async def test_chat_linked_to_another_account_is_refused(
    client: Client, link_telegram: LinkTelegram, telegram: Telegram
) -> None:
    await register(client, "masha@example.com")
    await link_telegram()
    await register(client, "petya@example.com")
    code = (await client.post("/api/accounts/telegram/link-code")).json()["code"]

    await telegram.write(f"/start {code}")

    assert telegram.replies == [messages.CHAT_TAKEN]


async def test_start_without_a_code_tells_how_to_link(
    client: Client, link_telegram: LinkTelegram, telegram: Telegram
) -> None:
    await telegram.write("/start")
    await register(client)
    await link_telegram()
    await telegram.write("/start")

    assert telegram.replies == [messages.START_NOT_LINKED, messages.START_LINKED]


async def test_anything_else_gets_the_help_text(telegram: Telegram) -> None:
    await telegram.write("/help")
    await telegram.write("привет")

    assert telegram.replies == [messages.HELP, messages.HELP]


async def test_bot_stays_silent_in_group_chats(client: Client, telegram: Telegram, db_session: AsyncSession) -> None:
    await register(client)
    code = (await client.post("/api/accounts/telegram/link-code")).json()["code"]

    await telegram.write(f"/start {code}", chat_id=-100123, chat_type="group")

    assert telegram.session.requests == []
    assert await accounts.find_user_id_by_telegram_chat(db_session, -100123) is None


# Result of a step


async def test_done_marks_the_step_records_an_event_and_asks_how_it_went(
    client: Client,
    db_session: AsyncSession,
    fake_planning: FakePlanning,
    link_telegram: LinkTelegram,
    telegram: Telegram,
) -> None:
    user_id = await register(client)
    await link_telegram()
    step = await fake_planning.add_step(db_session, user_id, "Курс по Python", deadline_on=DEADLINE)

    await telegram.tap(f"d:{step.id}")

    assert fake_planning.steps[step.id].status is planning.StepStatus.DONE
    (event,) = await events_of(db_session)
    assert (event.type, event.origin, event.user_id, event.step_id) == ("step_result", "user", user_id, step.id)
    assert event.payload == {"status": "done", "previous_status": "planned", "result": None, "via": "telegram"}
    (edit,) = telegram.edits
    assert edit.text == "Отметил как сделанное: Курс по Python. Как далось?"
    assert telegram.buttons(edit) == [f"e:{step.id}", f"o:{step.id}", f"h:{step.id}"]
    assert len(telegram.session.of_type(AnswerCallbackQuery)) == 1


async def test_second_tap_on_done_changes_nothing_and_records_no_second_event(
    client: Client,
    db_session: AsyncSession,
    fake_planning: FakePlanning,
    link_telegram: LinkTelegram,
    telegram: Telegram,
) -> None:
    user_id = await register(client)
    await link_telegram()
    step = await fake_planning.add_step(db_session, user_id, deadline_on=DEADLINE)

    await telegram.tap(f"d:{step.id}")
    await telegram.tap(f"d:{step.id}")

    assert len(await events_of(db_session)) == 1
    assert telegram.edits[-1].text == messages.ALREADY_MARKED
    assert telegram.buttons(telegram.edits[-1]) == []


async def test_not_done_marks_the_step_failed(
    client: Client,
    db_session: AsyncSession,
    fake_planning: FakePlanning,
    link_telegram: LinkTelegram,
    telegram: Telegram,
) -> None:
    user_id = await register(client)
    await link_telegram()
    step = await fake_planning.add_step(db_session, user_id, "Отбор на стажировку", deadline_on=DEADLINE)

    await telegram.tap(f"f:{step.id}")

    assert fake_planning.steps[step.id].status is planning.StepStatus.FAILED
    (event,) = await events_of(db_session)
    assert event.payload["status"] == "failed"
    assert str(telegram.edits[0].text).startswith("Записал, что не получилось: Отбор на стажировку.")
    assert telegram.buttons(telegram.edits[0]) == []


async def test_finished_step_cannot_be_turned_into_failed(
    client: Client,
    db_session: AsyncSession,
    fake_planning: FakePlanning,
    link_telegram: LinkTelegram,
    telegram: Telegram,
) -> None:
    user_id = await register(client)
    await link_telegram()
    step = await fake_planning.add_step(db_session, user_id, deadline_on=DEADLINE)
    await telegram.tap(f"d:{step.id}")

    await telegram.tap(f"f:{step.id}")

    assert fake_planning.steps[step.id].status is planning.StepStatus.DONE
    assert len(await events_of(db_session)) == 1
    assert telegram.edits[-1].text == messages.ALREADY_MARKED


async def test_entering_a_result_offers_choices_and_writes_the_chosen_one(
    client: Client,
    db_session: AsyncSession,
    fake_planning: FakePlanning,
    link_telegram: LinkTelegram,
    telegram: Telegram,
) -> None:
    user_id = await register(client)
    await link_telegram()
    step = await fake_planning.add_step(db_session, user_id, "Олимпиада «Физтех»", deadline_on=DEADLINE)

    await telegram.tap(f"r:{step.id}")

    assert telegram.edits[0].text == "Какой результат: Олимпиада «Физтех»?"
    assert telegram.buttons(telegram.edits[0]) == [f"p:{step.id}", f"z:{step.id}", f"w:{step.id}"]
    assert fake_planning.steps[step.id].status is planning.StepStatus.PLANNED
    assert await events_of(db_session) == []

    await telegram.tap(f"z:{step.id}")

    assert fake_planning.steps[step.id].status is planning.StepStatus.DONE
    assert fake_planning.results[step.id] == {"result": "prize_winner"}
    (event,) = await events_of(db_session)
    assert event.payload["result"] == "prize_winner"
    assert telegram.edits[1].text == "Записал результат «призёр»: Олимпиада «Физтех». Как далось?"


async def test_feedback_tap_is_saved_and_adjusts_the_skills_the_step_gave(
    client: Client,
    db_session: AsyncSession,
    fake_planning: FakePlanning,
    link_telegram: LinkTelegram,
    telegram: Telegram,
) -> None:
    user_id = await register(client)
    await link_telegram()
    step = await fake_planning.add_step(db_session, user_id, deadline_on=DEADLINE)
    await profile.ensure_skill(db_session, code="python", name="Python", domain="programming")
    await telegram.tap(f"d:{step.id}")
    # Planning adds the step's outcomes to the profile when the step is done.
    await profile.record_step_result(
        db_session,
        user_id,
        step_id=step.id,
        title=step.title,
        result=profile.AchievementResult.PARTICIPANT,
        skill_levels={"python": 2},
    )
    await db_session.commit()

    await telegram.tap(f"h:{step.id}")

    assert fake_planning.feedback[step.id] is planning.StepFeedback.HARD
    assert telegram.edits[-1].text == messages.FEEDBACK_SAVED
    await db_session.rollback()
    assert await profile.get_skill_levels(db_session, user_id) == {"python": 1}
    assert len(await events_of(db_session)) == 1


async def test_feedback_is_only_for_finished_steps(
    client: Client,
    db_session: AsyncSession,
    fake_planning: FakePlanning,
    link_telegram: LinkTelegram,
    telegram: Telegram,
) -> None:
    user_id = await register(client)
    await link_telegram()
    step = await fake_planning.add_step(db_session, user_id, deadline_on=DEADLINE)

    await telegram.tap(f"e:{step.id}")

    assert telegram.edits[0].text == messages.FEEDBACK_NOT_DONE
    assert fake_planning.feedback == {}


async def test_step_of_another_person_looks_missing(
    client: Client,
    db_session: AsyncSession,
    fake_planning: FakePlanning,
    link_telegram: LinkTelegram,
    telegram: Telegram,
) -> None:
    masha = await register(client, "masha@example.com")
    step = await fake_planning.add_step(db_session, masha, deadline_on=DEADLINE)
    await register(client, "petya@example.com")
    await link_telegram()

    await telegram.tap(f"d:{step.id}")

    assert telegram.edits[0].text == messages.STEP_NOT_FOUND
    assert fake_planning.steps[step.id].status is planning.StepStatus.PLANNED
    assert await events_of(db_session) == []


async def test_tap_from_an_unlinked_chat_is_refused(
    client: Client, db_session: AsyncSession, fake_planning: FakePlanning, telegram: Telegram
) -> None:
    user_id = await register(client)
    step = await fake_planning.add_step(db_session, user_id, deadline_on=DEADLINE)

    await telegram.tap(f"d:{step.id}")

    assert telegram.edits[0].text == messages.NOT_LINKED
    assert fake_planning.steps[step.id].status is planning.StepStatus.PLANNED


async def test_unknown_step_and_foreign_buttons_are_answered_politely(
    client: Client, fake_planning: FakePlanning, link_telegram: LinkTelegram, telegram: Telegram
) -> None:
    await register(client)
    await link_telegram()

    await telegram.tap(f"d:{uuid.uuid4()}")
    await telegram.tap("something-else")

    assert [edit.text for edit in telegram.edits] == [messages.STEP_NOT_FOUND, messages.UNKNOWN_BUTTON]


# The real client against a replaced transport


async def test_gateway_sends_text_and_buttons_through_the_bot_api() -> None:
    session = FakeTelegramSession()
    gateway = AiogramGateway(build_bot("42:TEST", session))
    step_id = uuid.uuid4()

    await gateway.send(CHAT_ID, messages.result_request("Олимпиада", DEADLINE, step_id))
    await gateway.send(CHAT_ID, BotMessage("Просто текст"))

    first, second = session.of_type(SendMessage)
    assert (first.chat_id, first.text) == (CHAT_ID, "Дедлайн прошёл 20 декабря: Олимпиада. Как всё прошло?")
    assert first.reply_markup is not None
    rows = first.reply_markup.inline_keyboard  # type: ignore[union-attr]
    assert [[button.text for button in row] for row in rows] == [["Сделал", "Не сделал"], ["Ввести результат"]]
    assert rows[0][0].callback_data == f"d:{step_id}"
    assert second.reply_markup is None


async def test_gateway_tells_a_blocked_bot_from_a_network_failure() -> None:
    session = FakeTelegramSession()
    gateway = AiogramGateway(build_bot("42:TEST", session))

    session.forbid = True
    with pytest.raises(TelegramDeliveryError) as blocked:
        await gateway.send(CHAT_ID, BotMessage("Привет"))
    session.forbid, session.offline = False, True
    with pytest.raises(TelegramDeliveryError) as offline:
        await gateway.send(CHAT_ID, BotMessage("Привет"))

    assert blocked.value.permanent is True
    assert offline.value.permanent is False


async def test_bot_process_idles_when_no_token_is_configured() -> None:
    with pytest.raises(TimeoutError):
        await asyncio.wait_for(run_bot(), timeout=0.2)
