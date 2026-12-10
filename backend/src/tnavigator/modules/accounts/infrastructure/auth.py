"""Stateless authentication: a signed JWT in an HttpOnly cookie (or an ``Authorization`` header)."""

import uuid
from datetime import timedelta
from typing import Any

from litestar import Request
from litestar.connection import ASGIConnection
from litestar.handlers import BaseRouteHandler
from litestar.security.jwt import JWTCookieAuth, Token

from tnavigator.config import get_settings
from tnavigator.db import get_sessionmaker
from tnavigator.errors import NotAllowedError
from tnavigator.modules.accounts.domain.user import User
from tnavigator.modules.accounts.infrastructure import repository

AuthRequest = Request[User, Token, Any]
"""A request that passed authentication: ``request.user`` is the current ``User``."""


async def _retrieve_user(token: Token, _: ASGIConnection[Any, Any, Any, Any]) -> User | None:
    try:
        user_id = uuid.UUID(token.sub)
    except ValueError:
        return None
    async with get_sessionmaker()() as session:
        row = await repository.get_user_row(session, user_id)
    return repository.to_user(row) if row else None


def _build_auth() -> JWTCookieAuth[User, Token]:
    settings = get_settings()
    return JWTCookieAuth[User, Token](
        retrieve_user_handler=_retrieve_user,
        token_secret=settings.jwt_secret,
        default_token_expiration=timedelta(hours=settings.access_token_ttl_hours),
        key="tnav_session",
        secure=settings.cookie_secure,
        samesite="lax",
        # Everything is private unless a handler says ``exclude_from_auth=True``.
        exclude=["^/schema", "^/api/health"],
    )


jwt_auth = _build_auth()


def require_staff(connection: ASGIConnection[Any, User, Token, Any], _: BaseRouteHandler) -> None:
    """Guard for the staff-only screens."""
    if not connection.user.is_staff:
        raise NotAllowedError("Этот раздел доступен только команде")
