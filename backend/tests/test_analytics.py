"""Product analytics plumbing: off without a key, sent only after a commit, never in the person's way."""

import uuid
from typing import Any

import pytest
from litestar import Litestar
from litestar.testing import AsyncTestClient
from sqlalchemy import text

from tests.conftest import RecordedAnalytics
from tnavigator import analytics
from tnavigator.config import get_settings
from tnavigator.db import get_sessionmaker

USER = uuid.UUID("00000000-0000-4000-8000-000000000001")


async def test_event_is_sent_once_the_transaction_is_committed(analytics_events: RecordedAnalytics) -> None:
    async with get_sessionmaker()() as session:
        await session.execute(text("SELECT 1"))
        analytics.capture_after_commit(session, USER, "strategy_selected", {"strategy": "exams"})
        assert analytics_events.sent == []

        await session.commit()

    assert analytics_events.sent == [("strategy_selected", str(USER), {"strategy": "exams"})]


async def test_rolled_back_event_is_never_sent(analytics_events: RecordedAnalytics) -> None:
    async with get_sessionmaker()() as session:
        await session.execute(text("SELECT 1"))
        analytics.capture_after_commit(session, USER, "replan_finished", {"success": True})
        await session.rollback()
        # The same session goes on: only what is captured after the rollback is sent.
        await session.execute(text("SELECT 1"))
        analytics.capture_after_commit(session, USER, "replan_requested")
        await session.commit()

    assert [name for name, _, _ in analytics_events.sent] == ["replan_requested"]


async def test_event_survives_a_savepoint_that_was_rolled_back(analytics_events: RecordedAnalytics) -> None:
    async with get_sessionmaker()() as session:
        analytics.capture_after_commit(session, USER, "replan_requested")
        savepoint = await session.begin_nested()
        await savepoint.rollback()
        await session.commit()

    assert [name for name, _, _ in analytics_events.sent] == ["replan_requested"]


async def test_failing_posthog_does_not_reach_the_caller(caplog: pytest.LogCaptureFixture) -> None:
    class Broken:
        def capture(self, event: str, *, distinct_id: str, properties: dict[str, Any]) -> None:
            raise ConnectionError("posthog is down")

    analytics.use_sink(Broken())

    analytics.capture(USER, "action_started", {"kind": "step_done"})

    assert "Analytics event action_started was not sent" in caplog.text


def test_without_a_key_nothing_is_set_up(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("TNAV_POSTHOG_API_KEY", raising=False)
    get_settings.cache_clear()
    analytics.reset()
    try:
        assert get_settings().posthog_api_key is None
        analytics.capture(USER, "action_started")  # no error, nowhere to send
        assert analytics._sink() is None
    finally:
        get_settings.cache_clear()


def test_empty_key_from_compose_means_off(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TNAV_POSTHOG_API_KEY", "")
    get_settings.cache_clear()
    try:
        assert get_settings().posthog_api_key is None
        assert get_settings().posthog_host == "https://eu.i.posthog.com"
    finally:
        get_settings.cache_clear()


async def register(client: AsyncTestClient[Litestar]) -> None:
    response = await client.post(
        "/api/accounts/register",
        json={
            "email": "masha@example.com",
            "password": "correct horse battery",
            "age_confirmed": True,
            "consent": True,
        },
    )
    assert response.status_code == 201, response.text


async def test_frontend_gets_nothing_when_analytics_is_off(client: AsyncTestClient[Litestar]) -> None:
    await register(client)

    response = await client.get("/api/analytics/config")

    assert response.json() == {"posthog_key": None, "posthog_host": None}


async def test_frontend_gets_the_public_project_key(
    client: AsyncTestClient[Litestar], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TNAV_POSTHOG_API_KEY", "phc_public_project_key")
    monkeypatch.setenv("TNAV_POSTHOG_HOST", "https://posthog.example.org")
    get_settings.cache_clear()
    try:
        await register(client)
        response = await client.get("/api/analytics/config")
    finally:
        get_settings.cache_clear()

    assert response.json() == {"posthog_key": "phc_public_project_key", "posthog_host": "https://posthog.example.org"}


async def test_analytics_settings_are_not_given_to_strangers(client: AsyncTestClient[Litestar]) -> None:
    assert (await client.get("/api/analytics/config")).status_code == 401
