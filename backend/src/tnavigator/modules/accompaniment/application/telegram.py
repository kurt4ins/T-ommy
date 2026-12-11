"""What the module needs from Telegram. The real client talks to the Bot API, tests use a fake."""

from typing import Protocol

from tnavigator.modules.accompaniment.domain.messages import BotMessage


class TelegramDeliveryError(Exception):
    """A message was not delivered. ``permanent`` means a retry will not help (the person blocked the bot)."""

    def __init__(self, reason: str, *, permanent: bool) -> None:
        super().__init__(reason)
        self.permanent = permanent


class TelegramGateway(Protocol):
    async def send(self, chat_id: int, message: BotMessage) -> None:
        """Raises ``TelegramDeliveryError`` when the message did not go out."""
        ...
