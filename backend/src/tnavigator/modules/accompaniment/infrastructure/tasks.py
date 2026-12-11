"""Background tasks of the accompaniment module. Times in cron expressions are UTC."""

import logging
import uuid
from datetime import UTC, datetime
from typing import Any

from tnavigator.broker import broker
from tnavigator.db import session_scope
from tnavigator.modules.accompaniment.application import events, reminders, replanning
from tnavigator.modules.accompaniment.domain.values import OUTBOX_TOPIC_EVENT
from tnavigator.modules.accompaniment.infrastructure import repository
from tnavigator.modules.accompaniment.infrastructure.telegram import get_gateway
from tnavigator.modules.profile import interface as profile

logger = logging.getLogger(__name__)

DELIVERY_BATCH = 500

# The rebuild of plans is a reaction to every event. Registered here because the worker loads this file.
events.register_event_handler(replanning.rebuild_affected_plans)


async def _deliver_due() -> int:
    """Sends what is due. One transaction per message: a sent message is recorded before the next one starts."""
    gateway = get_gateway()
    if gateway is None:
        return 0
    now = datetime.now(UTC)
    async with session_scope() as session:
        ids = await repository.list_due_notification_ids(session, now, limit=DELIVERY_BATCH)
    sent = 0
    for notification_id in ids:
        try:
            async with session_scope() as session:
                outcome = await reminders.deliver(session, notification_id, gateway, now)
        except Exception:
            # One person's broken message must not hold back everybody else's.
            logger.exception("Notification %s failed", notification_id)
            continue
        sent += outcome is reminders.Delivery.SENT
    return sent


@broker.task(task_name="accompaniment.process_event")
async def process_event(event_id: str) -> bool:
    """Runs the reactions to one event. Safe to deliver twice: the second run does nothing."""
    async with session_scope() as session:
        processed = await events.process_event(session, uuid.UUID(event_id), datetime.now(UTC))
    if processed:
        # A change notice queued by the event goes out now rather than on the next minute.
        await _deliver_due()
    return processed


async def _send_to_queue(topic: str, payload: dict[str, Any]) -> None:
    if topic == OUTBOX_TOPIC_EVENT:
        await process_event.kiq(str(payload["event_id"]))
    else:
        logger.error("Outbox row with unknown topic %s was skipped", topic)


@broker.task(task_name="accompaniment.dispatch_outbox", schedule=[{"cron": "* * * * *"}])
async def dispatch_outbox() -> int:
    """Moves recorded events from the outbox table to the task queue."""
    async with session_scope() as session:
        return await events.dispatch_outbox(session, _send_to_queue, datetime.now(UTC))


async def _for_each_user(action: str, run: Any) -> int:
    async with session_scope() as session:
        user_ids = await profile.list_user_ids(session)
    total = 0
    for user_id in user_ids:
        try:
            async with session_scope() as session:
                total += await run(session, user_id) or 0
        except Exception:
            logger.exception("%s failed for user %s", action, user_id)
    return total


@broker.task(task_name="accompaniment.schedule_reminders", schedule=[{"cron": "*/10 * * * *"}])
async def schedule_reminders() -> int:
    """Queues the reminders that became due for every person and sends them."""
    now = datetime.now(UTC)
    await _for_each_user(
        "Scheduling reminders", lambda session, user_id: reminders.plan_user_reminders(session, user_id, now)
    )
    return await _deliver_due()


@broker.task(task_name="accompaniment.deliver_notifications", schedule=[{"cron": "* * * * *"}])
async def deliver_notifications() -> int:
    """Sends queued messages whose time has come, for example the ones held back by quiet hours."""
    return await _deliver_due()


@broker.task(task_name="accompaniment.report_missed_deadlines", schedule=[{"cron": "5 * * * *"}])
async def report_missed_deadlines() -> int:
    """Records ``deadline_missed`` for steps left without an answer after their deadline."""
    now = datetime.now(UTC)
    return await _for_each_user(
        "Reporting missed deadlines", lambda session, user_id: reminders.report_missed_deadlines(session, user_id, now)
    )
