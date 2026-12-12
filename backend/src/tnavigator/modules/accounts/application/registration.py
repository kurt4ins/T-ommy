"""Registration and login."""

import secrets
from datetime import UTC, datetime

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from tnavigator.modules.accounts.domain.user import (
    EmailTakenError,
    InvalidCredentialsError,
    InvalidEmailError,
    User,
    check_registration,
    normalize_email,
)
from tnavigator.modules.accounts.infrastructure import passwords, repository
from tnavigator.modules.accounts.infrastructure.models import UserModel


async def register_user(
    session: AsyncSession, *, email: str, password: str, age_confirmed: bool, consent: bool
) -> User:
    email = normalize_email(email)
    check_registration(password=password, age_confirmed=age_confirmed, consent=consent)
    if await repository.get_user_row_by_email(session, email) is not None:
        raise EmailTakenError

    now = datetime.now(UTC)
    row = UserModel(
        email=email,
        password_hash=await passwords.hash_password(password),
        age_confirmed_at=now,
        consent_at=now,
        calendar_token=secrets.token_urlsafe(32),
    )
    session.add(row)
    try:
        # A savepoint keeps the caller's transaction usable if a concurrent request took the email.
        async with session.begin_nested():
            await session.flush()
    except IntegrityError as exc:
        raise EmailTakenError from exc
    await session.refresh(row)
    return repository.to_user(row)


async def authenticate(session: AsyncSession, *, email: str, password: str) -> User:
    try:
        email = normalize_email(email)
    except InvalidEmailError:
        raise InvalidCredentialsError from None
    row = await repository.get_user_row_by_email(session, email)
    if not await passwords.verify_password(row.password_hash if row else None, password):
        raise InvalidCredentialsError
    assert row is not None  # noqa: S101 - verify_password is False for an unknown user
    if passwords.needs_rehash(row.password_hash):
        row.password_hash = await passwords.hash_password(password)
    return repository.to_user(row)
