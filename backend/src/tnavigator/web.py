"""HTTP plumbing shared by the modules' controllers."""

from collections.abc import AsyncIterator

from litestar.di import NamedDependency
from sqlalchemy.ext.asyncio import AsyncSession

from tnavigator.db import get_sessionmaker

DB_SESSION_KEY = "db_session"

DbSession = NamedDependency[AsyncSession]
"""Annotate a handler parameter ``db_session: DbSession`` to get the request's database session."""


async def provide_db_session() -> AsyncIterator[AsyncSession]:
    """One transaction per request: committed when the handler succeeds, rolled back when it raises."""
    async with get_sessionmaker()() as session:
        try:
            yield session
            await session.commit()
        except BaseException:
            await session.rollback()
            raise
