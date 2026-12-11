"""The Telegram bot process: receives messages and button taps by long polling.

    python -m tnavigator.modules.accompaniment.infrastructure.bot

Handlers are thin: the behaviour lives in ``application/bot.py``.
"""

import asyncio
import logging

from aiogram import Bot, Dispatcher, F, Router
from aiogram.enums import ChatType
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.types import CallbackQuery, Message

from tnavigator.config import get_settings
from tnavigator.db import session_scope
from tnavigator.modules.accompaniment.application import bot as cases
from tnavigator.modules.accompaniment.domain import messages
from tnavigator.modules.accompaniment.infrastructure.telegram import build_bot, to_markup

logger = logging.getLogger(__name__)


def build_dispatcher() -> Dispatcher:
    router = Router()
    # The bot talks to a person one to one; in a group it would leak reminders to everybody.
    router.message.filter(F.chat.type == ChatType.PRIVATE)

    @router.message(CommandStart())
    async def on_start(message: Message, command: CommandObject) -> None:
        async with session_scope() as session:
            reply = await cases.start(session, message.chat.id, command.args)
        await message.answer(reply.text, reply_markup=to_markup(reply.keyboard))

    @router.message(Command("help"))
    async def on_help(message: Message) -> None:
        await message.answer(messages.HELP)

    @router.message()
    async def on_anything_else(message: Message) -> None:
        await message.answer(messages.HELP)

    @router.callback_query()
    async def on_button(callback: CallbackQuery) -> None:
        async with session_scope() as session:
            reply = await cases.press(session, callback.from_user.id, callback.data)
        await callback.answer()
        if isinstance(callback.message, Message):
            # The answer replaces the question, so the buttons cannot be pressed twice.
            await callback.message.edit_text(reply.text, reply_markup=to_markup(reply.keyboard))

    dispatcher = Dispatcher()
    dispatcher.include_router(router)
    return dispatcher


async def run(bot: Bot | None = None) -> None:
    token = get_settings().telegram_bot_token
    if bot is None and not token:
        # Stay up instead of exiting: a restart loop in Compose would only add noise.
        logger.warning("TNAV_TELEGRAM_BOT_TOKEN is not set: the bot is idle, reminders are not sent")
        await asyncio.Event().wait()
        return
    bot = bot or build_bot(token or "")
    await build_dispatcher().start_polling(bot)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    asyncio.run(run())
