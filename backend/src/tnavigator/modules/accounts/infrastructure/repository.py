"""Queries over the accounts tables."""

import uuid
from datetime import datetime

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from tnavigator.modules.accounts.domain.user import User
from tnavigator.modules.accounts.infrastructure.models import TelegramLinkCodeModel, TelegramLinkModel, UserModel


def to_user(row: UserModel) -> User:
    return User(
        id=row.id,
        email=row.email,
        is_staff=row.is_staff,
        age_confirmed_at=row.age_confirmed_at,
        consent_at=row.consent_at,
        created_at=row.created_at,
    )


async def get_user_row(session: AsyncSession, user_id: uuid.UUID) -> UserModel | None:
    return await session.get(UserModel, user_id)


async def get_user_row_by_email(session: AsyncSession, email: str) -> UserModel | None:
    return await session.scalar(select(UserModel).where(UserModel.email == email))


async def get_user_row_by_calendar_token(session: AsyncSession, token: str) -> UserModel | None:
    return await session.scalar(select(UserModel).where(UserModel.calendar_token == token))


async def get_telegram_link(session: AsyncSession, user_id: uuid.UUID) -> TelegramLinkModel | None:
    return await session.scalar(select(TelegramLinkModel).where(TelegramLinkModel.user_id == user_id))


async def get_telegram_link_by_chat(session: AsyncSession, chat_id: int) -> TelegramLinkModel | None:
    return await session.scalar(select(TelegramLinkModel).where(TelegramLinkModel.chat_id == chat_id))


async def delete_telegram_link(session: AsyncSession, user_id: uuid.UUID) -> None:
    await session.execute(delete(TelegramLinkModel).where(TelegramLinkModel.user_id == user_id))


async def delete_link_codes(session: AsyncSession, user_id: uuid.UUID) -> None:
    await session.execute(delete(TelegramLinkCodeModel).where(TelegramLinkCodeModel.user_id == user_id))


async def take_valid_link_code(session: AsyncSession, code: str, now: datetime) -> TelegramLinkCodeModel | None:
    """Locks the row so that two concurrent attempts cannot both use one code."""
    return await session.scalar(
        select(TelegramLinkCodeModel)
        .where(TelegramLinkCodeModel.code == code, TelegramLinkCodeModel.expires_at > now)
        .with_for_update()
    )
