"""Public interface of the accounts module.

Other modules import only from this file. Every function takes the caller's
``AsyncSession`` and takes part in the caller's transaction.
"""

import secrets
import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from tnavigator.modules.accounts.application.telegram import link_telegram
from tnavigator.modules.accounts.domain.user import (
    TelegramChatTakenError,
    TelegramLinkCodeInvalidError,
    User,
    UserNotFoundError,
)
from tnavigator.modules.accounts.infrastructure import repository
from tnavigator.modules.accounts.infrastructure.auth import AuthRequest, require_staff

__all__ = [
    "AuthRequest",
    "TelegramChatTakenError",
    "TelegramLinkCodeInvalidError",
    "User",
    "UserNotFoundError",
    "find_user_id_by_calendar_token",
    "find_user_id_by_telegram_chat",
    "get_calendar_token",
    "get_telegram_chat_id",
    "get_user",
    "link_telegram",
    "require_staff",
    "rotate_calendar_token",
]


async def get_user(session: AsyncSession, user_id: uuid.UUID) -> User:
    row = await repository.get_user_row(session, user_id)
    if row is None:
        raise UserNotFoundError
    return repository.to_user(row)


async def get_calendar_token(session: AsyncSession, user_id: uuid.UUID) -> str:
    """The secret that makes up the person's calendar subscription link."""
    row = await repository.get_user_row(session, user_id)
    if row is None:
        raise UserNotFoundError
    return row.calendar_token


async def rotate_calendar_token(session: AsyncSession, user_id: uuid.UUID) -> str:
    """Replaces the calendar secret and returns the new one. The previous subscription link stops working."""
    row = await repository.get_user_row(session, user_id)
    if row is None:
        raise UserNotFoundError
    row.calendar_token = secrets.token_urlsafe(32)
    await session.flush()
    return row.calendar_token


async def find_user_id_by_calendar_token(session: AsyncSession, token: str) -> uuid.UUID | None:
    row = await repository.get_user_row_by_calendar_token(session, token)
    return row.id if row else None


async def get_telegram_chat_id(session: AsyncSession, user_id: uuid.UUID) -> int | None:
    """``None`` means the person has not linked Telegram: reminders cannot be delivered."""
    link = await repository.get_telegram_link(session, user_id)
    return link.chat_id if link else None


async def find_user_id_by_telegram_chat(session: AsyncSession, chat_id: int) -> uuid.UUID | None:
    link = await repository.get_telegram_link_by_chat(session, chat_id)
    return link.user_id if link else None
