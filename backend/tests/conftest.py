"""Shared fixtures. Tests run against a real PostgreSQL database created by the migrations."""

import os
import subprocess
import sys
from collections.abc import AsyncIterator, Iterator
from pathlib import Path
from typing import Any

DEFAULT_TEST_DATABASE_URL = "postgresql+asyncpg://tnav:tnav@localhost:5432/tnavigator_test"

# Settings are read on import, so the environment is prepared before the application is imported.
os.environ["TNAV_ENVIRONMENT"] = "test"
os.environ["TNAV_DATABASE_URL"] = os.environ.get("TNAV_TEST_DATABASE_URL", DEFAULT_TEST_DATABASE_URL)
os.environ["TNAV_JWT_SECRET"] = "test-secret-not-used-anywhere-else"

import pytest
from litestar import Litestar
from litestar.testing import AsyncTestClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from tnavigator import analytics
from tnavigator.app import create_app
from tnavigator.config import get_settings
from tnavigator.db import get_engine, get_sessionmaker
from tnavigator.models import Base

BACKEND_DIR = Path(__file__).resolve().parent.parent


def run_alembic(*args: str) -> subprocess.CompletedProcess[str]:
    """Runs Alembic the way a developer does, in a separate process."""
    return subprocess.run(  # noqa: S603
        [sys.executable, "-m", "alembic", *args],
        cwd=BACKEND_DIR,
        env=os.environ.copy(),
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.fixture(scope="session", autouse=True)
async def _migrated_database() -> None:
    """Rebuilds the test database from scratch with the real migrations."""
    database = get_settings().database_url.rsplit("/", 1)[-1]
    if not database.endswith("_test"):
        pytest.exit(f"Refusing to wipe database {database!r}: the test database name must end with '_test'", 2)
    async with get_engine().begin() as connection:
        await connection.execute(text("DROP SCHEMA public CASCADE"))
        await connection.execute(text("CREATE SCHEMA public"))
    result = run_alembic("upgrade", "head")
    if result.returncode != 0:
        pytest.exit(f"Migrations failed:\n{result.stdout}\n{result.stderr}", 2)


@pytest.fixture(autouse=True)
async def _clean_tables() -> AsyncIterator[None]:
    """Every test starts with empty tables."""
    yield
    tables = ", ".join(f'"{table.name}"' for table in Base.metadata.sorted_tables)
    async with get_engine().begin() as connection:
        await connection.execute(text(f"TRUNCATE {tables} CASCADE"))


@pytest.fixture
def app() -> Litestar:
    return create_app()


@pytest.fixture
async def client(app: Litestar) -> AsyncIterator[AsyncTestClient[Litestar]]:
    async with AsyncTestClient(app=app) as test_client:
        yield test_client


@pytest.fixture
async def db_session() -> AsyncIterator[AsyncSession]:
    """A session for arranging data and checking what the code under test wrote."""
    async with get_sessionmaker()() as session:
        yield session


class RecordedAnalytics:
    """Product analytics events the code sent, instead of PostHog."""

    def __init__(self) -> None:
        self.sent: list[tuple[str, str, dict[str, Any]]] = []

    def capture(self, event: str, *, distinct_id: str, properties: dict[str, Any]) -> None:
        self.sent.append((event, distinct_id, properties))

    def named(self, event: str) -> list[dict[str, Any]]:
        return [properties for name, _, properties in self.sent if name == event]


@pytest.fixture(autouse=True)
def _no_analytics() -> Iterator[None]:
    """Nothing is ever sent to PostHog from tests, whatever the environment says."""
    analytics.use_sink(None)
    yield
    analytics.reset()


@pytest.fixture
def analytics_events() -> RecordedAnalytics:
    recorded = RecordedAnalytics()
    analytics.use_sink(recorded)
    return recorded
