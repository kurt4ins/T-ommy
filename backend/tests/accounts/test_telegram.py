"""Linking Telegram with a one-time code: the API issues it, the bot redeems it through the interface."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from litestar import Litestar
from litestar.testing import AsyncTestClient
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from tnavigator.modules.accounts import interface as accounts
from tnavigator.modules.accounts.infrastructure.models import TelegramLinkCodeModel

type Client = AsyncTestClient[Litestar]

CHAT_ID = 5_000_000_001


async def register(client: Client, email: str = "masha@example.com") -> str:
    response = await client.post(
        "/api/accounts/register",
        json={"email": email, "password": "correct horse battery", "age_confirmed": True, "consent": True},
    )
    user_id: str = response.json()["id"]
    return user_id


async def issue_code(client: Client) -> str:
    response = await client.post("/api/accounts/telegram/link-code")
    assert response.status_code == 201
    code: str = response.json()["code"]
    return code


async def test_code_links_chat_to_account(client: Client, db_session: AsyncSession) -> None:
    user_id = await register(client)
    code = await issue_code(client)

    linked_user_id = await accounts.link_telegram(db_session, code=code, chat_id=CHAT_ID)
    await db_session.commit()

    assert str(linked_user_id) == user_id
    assert await accounts.get_telegram_chat_id(db_session, linked_user_id) == CHAT_ID
    assert await accounts.find_user_id_by_telegram_chat(db_session, CHAT_ID) == linked_user_id
    assert (await client.get("/api/accounts/me")).json()["telegram_linked"] is True


async def test_code_works_once(client: Client, db_session: AsyncSession) -> None:
    await register(client)
    code = await issue_code(client)
    await accounts.link_telegram(db_session, code=code, chat_id=CHAT_ID)
    await db_session.commit()

    with pytest.raises(accounts.TelegramLinkCodeInvalidError):
        await accounts.link_telegram(db_session, code=code, chat_id=CHAT_ID + 1)


async def test_new_code_cancels_the_previous_one(client: Client, db_session: AsyncSession) -> None:
    await register(client)
    first = await issue_code(client)
    second = await issue_code(client)

    with pytest.raises(accounts.TelegramLinkCodeInvalidError):
        await accounts.link_telegram(db_session, code=first, chat_id=CHAT_ID)
    await accounts.link_telegram(db_session, code=second, chat_id=CHAT_ID)


async def test_expired_code_is_rejected(client: Client, db_session: AsyncSession) -> None:
    await register(client)
    code = await issue_code(client)
    await db_session.execute(update(TelegramLinkCodeModel).values(expires_at=datetime.now(UTC) - timedelta(seconds=1)))
    await db_session.commit()

    with pytest.raises(accounts.TelegramLinkCodeInvalidError):
        await accounts.link_telegram(db_session, code=code, chat_id=CHAT_ID)


async def test_chat_cannot_be_linked_to_two_accounts(client: Client, db_session: AsyncSession) -> None:
    await register(client, "masha@example.com")
    await accounts.link_telegram(db_session, code=await issue_code(client), chat_id=CHAT_ID)
    await db_session.commit()
    client.cookies.clear()

    await register(client, "petya@example.com")
    code = await issue_code(client)

    with pytest.raises(accounts.TelegramChatTakenError):
        await accounts.link_telegram(db_session, code=code, chat_id=CHAT_ID)


async def test_linking_another_chat_replaces_the_link(client: Client, db_session: AsyncSession) -> None:
    await register(client)
    user_id = await accounts.link_telegram(db_session, code=await issue_code(client), chat_id=CHAT_ID)
    await db_session.commit()

    await accounts.link_telegram(db_session, code=await issue_code(client), chat_id=CHAT_ID + 1)
    await db_session.commit()

    assert await accounts.get_telegram_chat_id(db_session, user_id) == CHAT_ID + 1
    assert await accounts.find_user_id_by_telegram_chat(db_session, CHAT_ID) is None


async def test_unlink(client: Client, db_session: AsyncSession) -> None:
    await register(client)
    user_id = await accounts.link_telegram(db_session, code=await issue_code(client), chat_id=CHAT_ID)
    await db_session.commit()

    response = await client.delete("/api/accounts/telegram")

    assert response.status_code == 204
    assert await accounts.get_telegram_chat_id(db_session, user_id) is None


async def test_link_code_requires_authentication(client: Client, db_session: AsyncSession) -> None:
    assert (await client.post("/api/accounts/telegram/link-code")).status_code == 401
    assert (await db_session.scalars(select(TelegramLinkCodeModel))).all() == []


async def test_calendar_token_identifies_the_user(client: Client, db_session: AsyncSession) -> None:
    user_id = await register(client)
    user = await accounts.get_user(db_session, uuid.UUID(user_id))

    token = await accounts.get_calendar_token(db_session, user.id)

    assert await accounts.find_user_id_by_calendar_token(db_session, token) == user.id
    assert await accounts.find_user_id_by_calendar_token(db_session, "wrong") is None
