"""HTTP endpoints of the accounts module."""

import uuid
from datetime import datetime, timedelta
from typing import Annotated

import msgspec
from litestar import Controller, Response, delete, get, post
from litestar.datastructures import Cookie
from litestar.params import Body
from litestar.status_codes import HTTP_200_OK, HTTP_201_CREATED, HTTP_204_NO_CONTENT
from sqlalchemy.ext.asyncio import AsyncSession

from tnavigator.config import get_settings
from tnavigator.modules.accounts.application import registration, telegram
from tnavigator.modules.accounts.domain.user import User
from tnavigator.modules.accounts.infrastructure import repository
from tnavigator.modules.accounts.infrastructure.auth import AuthRequest, jwt_auth
from tnavigator.web import DbSession


class RegisterRequest(msgspec.Struct):
    email: str
    password: str
    age_confirmed: bool
    """The person confirms they are 14 or older."""
    consent: bool
    """The person agrees to the processing of their data."""


class LoginRequest(msgspec.Struct):
    email: str
    password: str


class UserResponse(msgspec.Struct):
    id: uuid.UUID
    email: str
    is_staff: bool
    telegram_linked: bool
    created_at: datetime


class TelegramLinkCodeResponse(msgspec.Struct):
    code: str
    expires_at: datetime


async def _user_response(session: AsyncSession, user: User) -> UserResponse:
    link = await repository.get_telegram_link(session, user.id)
    return UserResponse(
        id=user.id,
        email=user.email,
        is_staff=user.is_staff,
        telegram_linked=link is not None,
        created_at=user.created_at,
    )


class AccountsController(Controller):
    path = "/api/accounts"
    tags = ("accounts",)

    @post("/register", exclude_from_auth=True, status_code=HTTP_201_CREATED, summary="Register and sign in")
    async def register(self, data: Annotated[RegisterRequest, Body()], db_session: DbSession) -> Response[UserResponse]:
        user = await registration.register_user(
            db_session,
            email=data.email,
            password=data.password,
            age_confirmed=data.age_confirmed,
            consent=data.consent,
        )
        body = await _user_response(db_session, user)
        return jwt_auth.login(str(user.id), response_body=body, response_status_code=HTTP_201_CREATED)

    @post("/login", exclude_from_auth=True, status_code=HTTP_200_OK, summary="Sign in")
    async def login(self, data: Annotated[LoginRequest, Body()], db_session: DbSession) -> Response[UserResponse]:
        user = await registration.authenticate(db_session, email=data.email, password=data.password)
        body = await _user_response(db_session, user)
        return jwt_auth.login(str(user.id), response_body=body, response_status_code=HTTP_200_OK)

    @post("/logout", exclude_from_auth=True, status_code=HTTP_204_NO_CONTENT, summary="Sign out")
    async def logout(self) -> Response[None]:
        expired = Cookie(
            key=jwt_auth.key,
            path=jwt_auth.path,
            value="",
            max_age=0,
            httponly=True,
            secure=jwt_auth.secure,
            samesite=jwt_auth.samesite,
        )
        return Response(None, status_code=HTTP_204_NO_CONTENT, cookies=[expired])

    @get("/me", summary="Current user")
    async def me(self, request: AuthRequest, db_session: DbSession) -> UserResponse:
        return await _user_response(db_session, request.user)

    @post(
        "/telegram/link-code",
        status_code=HTTP_201_CREATED,
        summary="Issue a one-time code for linking the Telegram bot",
    )
    async def create_telegram_link_code(self, request: AuthRequest, db_session: DbSession) -> TelegramLinkCodeResponse:
        ttl = timedelta(minutes=get_settings().telegram_link_code_ttl_minutes)
        row = await telegram.create_link_code(db_session, request.user.id, ttl=ttl)
        return TelegramLinkCodeResponse(code=row.code, expires_at=row.expires_at)

    @delete("/telegram", summary="Unlink Telegram")
    async def unlink_telegram(self, request: AuthRequest, db_session: DbSession) -> None:
        await telegram.unlink_telegram(db_session, request.user.id)
