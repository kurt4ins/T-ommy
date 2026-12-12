"""Product analytics: a few business events sent to PostHog for the three metrics of the hypothesis.

The metrics and the events behind them are described in ``docs/analytics.md``. What is sent:

- only the internal user id as ``distinct_id``: no email, name or anything typed by the person;
- only the properties the caller passes, which are codes, counts and flags.

Without ``TNAV_POSTHOG_API_KEY`` nothing is sent and nothing fails. A failure of PostHog never
reaches the person either: it is logged and forgotten.

An event about something written to the database is sent with ``capture_after_commit``: only once
the caller's transaction is committed, and never if it rolls back. A repeated delivery of a task
that rolled back the first time therefore does not count twice.
"""

import logging
import uuid
from collections.abc import Mapping
from typing import Any, Protocol

from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session, SessionTransaction

from tnavigator.config import get_settings

logger = logging.getLogger(__name__)

# Events sent by the backend. ``route_viewed`` and the link part of ``action_started`` come from the frontend.
STRATEGY_SELECTED = "strategy_selected"
ACTION_STARTED = "action_started"
STEP_MARKED = "step_marked"
RECOMMENDATION_VALIDATED = "recommendation_validated"
REPLAN_REQUESTED = "replan_requested"
REPLAN_FINISHED = "replan_finished"

_PENDING = "analytics_pending"
_LISTENING = "analytics_listening"


class Sink(Protocol):
    """Where events go. PostHog in production, a list in tests."""

    def capture(self, event: str, *, distinct_id: str, properties: dict[str, Any]) -> None: ...


class _PostHogSink:
    def __init__(self, api_key: str, host: str) -> None:
        from posthog import Posthog  # noqa: PLC0415 - not loaded at all when analytics is off

        self._client = Posthog(
            api_key,
            host=host,
            # Where the person is, by their IP, is not needed for any metric.
            disable_geoip=True,
            enable_exception_autocapture=False,
            log_captured_exceptions=False,
        )

    def capture(self, event: str, *, distinct_id: str, properties: dict[str, Any]) -> None:
        self._client.capture(event, distinct_id=distinct_id, properties=properties)

    def shutdown(self) -> None:
        self._client.shutdown()


class _State:
    sink: Sink | None = None
    configured = False


def _sink() -> Sink | None:
    if not _State.configured:
        settings = get_settings()
        if settings.posthog_api_key:
            _State.sink = _PostHogSink(settings.posthog_api_key, settings.posthog_host)
        _State.configured = True
    return _State.sink


def use_sink(sink: Sink | None) -> None:
    """Replaces where events go: a recording sink in tests, ``None`` to send nothing."""
    _State.sink = sink
    _State.configured = True


def reset() -> None:
    """Forgets the sink, so the next event reads the settings again."""
    _State.sink = None
    _State.configured = False


def shutdown() -> None:
    """Sends what is still queued. Called when a process stops."""
    sink = _State.sink
    if isinstance(sink, _PostHogSink):
        try:
            sink.shutdown()
        except Exception:
            logger.warning("PostHog did not flush its queue on shutdown", exc_info=True)


def capture(user_id: uuid.UUID, name: str, properties: Mapping[str, Any] | None = None) -> None:
    """Sends one event now. For events that do not depend on a transaction being committed."""
    sink = _sink()
    if sink is None:
        return
    try:
        sink.capture(name, distinct_id=str(user_id), properties=dict(properties or {}))
    except Exception:
        # Analytics must never break what the person is doing.
        logger.warning("Analytics event %s was not sent", name, exc_info=True)


def _send_pending(session: Session) -> None:
    for user_id, name, properties in session.info.pop(_PENDING, []):
        capture(user_id, name, properties)


def _drop_pending(session: Session, transaction: SessionTransaction) -> None:
    # After a commit the list is already sent; what is left when the outermost transaction ends was rolled back.
    # A savepoint that ends does not count: the transaction around it may still commit.
    if transaction.parent is None:
        session.info.pop(_PENDING, None)


def capture_after_commit(
    session: AsyncSession, user_id: uuid.UUID, name: str, properties: Mapping[str, Any] | None = None
) -> None:
    """Sends the event once the caller's transaction is committed. A rollback drops it."""
    if _sink() is None:
        return
    info = session.sync_session.info
    info.setdefault(_PENDING, []).append((user_id, name, dict(properties or {})))
    if not info.get(_LISTENING):
        event.listen(session.sync_session, "after_commit", _send_pending)
        event.listen(session.sync_session, "after_transaction_end", _drop_pending)
        info[_LISTENING] = True
