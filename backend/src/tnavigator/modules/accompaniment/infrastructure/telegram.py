"""The real Telegram client, on aiogram. Nothing here is used when the bot token is not set."""

from functools import cache

from aiogram import Bot
from aiogram.client.session.base import BaseSession
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest, TelegramForbiddenError, TelegramNotFound
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from tnavigator.config import get_settings
from tnavigator.modules.accompaniment.application.telegram import TelegramDeliveryError, TelegramGateway
from tnavigator.modules.accompaniment.domain.messages import BotMessage, Keyboard

# The chat is gone or closed to the bot: sending again will not help.
_PERMANENT_ERRORS = (TelegramForbiddenError, TelegramBadRequest, TelegramNotFound)


def to_markup(keyboard: Keyboard) -> InlineKeyboardMarkup | None:
    if not keyboard:
        return None
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=button.text, callback_data=button.data) for button in row] for row in keyboard
        ]
    )


def build_bot(token: str, session: BaseSession | None = None) -> Bot:
    """``session`` lets tests replace the HTTP transport, so no request ever leaves the process."""
    return Bot(token=token, session=session)


class AiogramGateway:
    def __init__(self, bot: Bot) -> None:
        self._bot = bot

    async def send(self, chat_id: int, message: BotMessage) -> None:
        try:
            await self._bot.send_message(chat_id, message.text, reply_markup=to_markup(message.keyboard))
        except _PERMANENT_ERRORS as error:
            raise TelegramDeliveryError(str(error), permanent=True) from error
        except TelegramAPIError as error:
            raise TelegramDeliveryError(str(error), permanent=False) from error


@cache
def get_gateway() -> TelegramGateway | None:
    """``None`` when the bot token is not configured: reminders are then not sent at all."""
    token = get_settings().telegram_bot_token
    return AiogramGateway(build_bot(token)) if token else None
