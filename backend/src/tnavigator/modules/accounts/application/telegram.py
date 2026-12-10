"""Linking a Telegram chat to an account with a one-time code.

The person presses a button in the profile and gets a code; the bot receives
the code in ``/start <code>`` and calls ``link_telegram``.
"""

import secrets
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from tnavigator.modules.accounts.domain.user import TelegramChatTakenError, TelegramLinkCodeInvalidError
from tnavigator.modules.accounts.infrastructure import repository
from tnavigator.modules.accounts.infrastructure.models import TelegramLinkCodeModel, TelegramLinkModel


async def create_link_code(session: AsyncSession, user_id: uuid.UUID, *, ttl: timedelta) -> TelegramLinkCodeModel:
    """Issues a fresh code; earlier codes of the person stop working."""
    await repository.delete_link_codes(session, user_id)
    row = TelegramLinkCodeModel(user_id=user_id, code=secrets.token_urlsafe(16), expires_at=datetime.now(UTC) + ttl)
    session.add(row)
    await session.flush()
    return row


async def link_telegram(session: AsyncSession, *, code: str, chat_id: int) -> uuid.UUID:
    """Binds the chat to the code's owner and returns the user id. The code is spent."""
    now = datetime.now(UTC)
    code_row = await repository.take_valid_link_code(session, code, now)
    if code_row is None:
        raise TelegramLinkCodeInvalidError
    user_id = code_row.user_id

    by_chat = await repository.get_telegram_link_by_chat(session, chat_id)
    if by_chat is not None and by_chat.user_id != user_id:
        raise TelegramChatTakenError

    await repository.delete_link_codes(session, user_id)
    if by_chat is None:
        # Relinking from another chat replaces the previous link.
        await repository.delete_telegram_link(session, user_id)
        session.add(TelegramLinkModel(user_id=user_id, chat_id=chat_id, linked_at=now))
    await session.flush()
    return user_id


async def unlink_telegram(session: AsyncSession, user_id: uuid.UUID) -> None:
    await repository.delete_telegram_link(session, user_id)
