"""Reminders: deciding what is due for a person, sending it, and noticing missed deadlines."""

import uuid
from datetime import datetime, timedelta
from enum import StrEnum
from zoneinfo import ZoneInfo

from sqlalchemy.ext.asyncio import AsyncSession

from tnavigator.config import get_settings as get_app_settings
from tnavigator.modules.accompaniment.application import events, replanning
from tnavigator.modules.accompaniment.application.settings import get_settings
from tnavigator.modules.accompaniment.application.telegram import TelegramDeliveryError, TelegramGateway
from tnavigator.modules.accompaniment.domain import messages, schedule
from tnavigator.modules.accompaniment.domain.impact import event_subject
from tnavigator.modules.accompaniment.domain.messages import BotMessage, DigestStep
from tnavigator.modules.accompaniment.domain.schedule import Clock, StepDeadline
from tnavigator.modules.accompaniment.domain.values import EventOrigin, EventType, NotificationKind, NotificationStatus
from tnavigator.modules.accompaniment.infrastructure import repository
from tnavigator.modules.accompaniment.infrastructure.models import NotificationModel
from tnavigator.modules.accounts import interface as accounts
from tnavigator.modules.planning import interface as planning

OPEN_STATUSES = frozenset({planning.StepStatus.PLANNED, planning.StepStatus.IN_PROGRESS})
SCHEDULED_KINDS = (
    NotificationKind.DEADLINE_7D,
    NotificationKind.DEADLINE_1D,
    NotificationKind.RESULT_REQUEST,
    NotificationKind.WEEKLY_DIGEST,
)
DEADLINE_KINDS = frozenset(
    {NotificationKind.DEADLINE_7D, NotificationKind.DEADLINE_1D, NotificationKind.RESULT_REQUEST}
)
DIGEST_LOOKAHEAD = timedelta(days=7)


class Delivery(StrEnum):
    SENT = "sent"
    WAITING = "waiting"  # quiet hours or a temporary Telegram failure: stays in the queue
    CANCELLED = "cancelled"
    FAILED = "failed"
    SKIPPED = "skipped"  # already handled, or another worker is sending it


def service_clock() -> Clock:
    settings = get_app_settings()
    return Clock(tz=ZoneInfo(settings.notifications_timezone), send_hour=settings.reminder_hour)


def is_open(step: planning.PlanStep) -> bool:
    return step.status in OPEN_STATUSES


def _deadline(step: planning.PlanStep) -> StepDeadline:
    return StepDeadline(step_id=step.id, deadline_on=step.deadline_on, is_open=is_open(step))


async def _accepted_steps(session: AsyncSession, user_id: uuid.UUID) -> tuple[planning.PlanStep, ...]:
    version = await planning.get_accepted_version(session, user_id)
    return version.steps if version else ()


async def plan_user_reminders(session: AsyncSession, user_id: uuid.UUID, now: datetime) -> None:
    """Brings the person's queue in line with the plan: adds what became due, cancels what stopped being true."""
    if await accounts.get_telegram_chat_id(session, user_id) is None:
        # Nowhere to send. Nothing is queued, so linking Telegram later does not release a pile of stale messages.
        await repository.cancel_pending_except(session, user_id, SCHEDULED_KINDS, keep=())
        return
    steps = await _accepted_steps(session, user_id)
    settings = await get_settings(session, user_id)
    clock = service_clock()
    due = schedule.due_deadline_reminders(
        [_deadline(step) for step in steps], now, clock, deadline_reminders=settings.deadline_reminders
    )
    if settings.weekly_digest and any(is_open(step) for step in steps):
        digest = schedule.due_digest(now, clock)
        if digest is not None:
            due.append(digest)
    await repository.add_notifications(session, user_id, due)
    await repository.cancel_pending_except(session, user_id, SCHEDULED_KINDS, keep=due)


async def report_missed_deadlines(session: AsyncSession, user_id: uuid.UUID, now: datetime) -> int:
    """Records ``deadline_missed`` for steps left unmarked after their deadline. Once per step and deadline."""
    clock = service_clock()
    grace_days = get_app_settings().deadline_missed_grace_days
    reported = 0
    for step in await _accepted_steps(session, user_id):
        if not schedule.is_missed(_deadline(step), now, clock, grace_days=grace_days) or step.deadline_on is None:
            continue
        deadline_on = step.deadline_on.isoformat()
        if await repository.missed_deadline_reported(session, step.id, deadline_on):
            continue
        await events.record_event(
            session,
            type=EventType.DEADLINE_MISSED,
            origin=EventOrigin.SYSTEM,
            user_id=user_id,
            step_id=step.id,
            opportunity_id=step.opportunity_id,
            payload={"deadline_on": deadline_on, "title": step.title},
        )
        reported += 1
    return reported


async def _deadline_message(
    session: AsyncSession, row: NotificationModel, kind: NotificationKind, now: datetime
) -> BotMessage | None:
    step = await planning.get_step(session, row.step_id) if row.step_id else None
    if step is None or step.deadline_on is None or not is_open(step):
        return None
    clock = service_clock()
    # The deadline may have moved since the message was queued: the queued moment must still be the right one.
    if schedule.reminder_moment(kind, step.deadline_on, clock) != row.scheduled_at:
        return None
    if not schedule.is_still_relevant(kind, step.deadline_on, now, clock):
        return None
    if kind is NotificationKind.DEADLINE_7D:
        return messages.deadline_in_week(step.title, step.deadline_on)
    if kind is NotificationKind.DEADLINE_1D:
        return messages.deadline_tomorrow(step.title, step.deadline_on)
    return messages.result_request(step.title, step.deadline_on, step.id)


async def _digest_message(session: AsyncSession, row: NotificationModel, now: datetime) -> BotMessage | None:
    if now - row.scheduled_at >= schedule.DIGEST_WINDOW:
        return None
    clock = service_clock()
    today = clock.today(now)
    monday = schedule.week_start(today)
    sunday = monday + timedelta(days=6)
    steps = [step for step in await _accepted_steps(session, row.user_id) if is_open(step)]
    this_week = [step for step in steps if step.week_start <= sunday and step.week_end >= monday]
    upcoming = [step for step in steps if step.deadline_on and today <= step.deadline_on <= today + DIGEST_LOOKAHEAD]
    upcoming.sort(key=lambda step: (step.deadline_on, step.title))
    return messages.weekly_digest(
        [DigestStep(step.title, step.hours_planned, step.deadline_on) for step in this_week],
        [DigestStep(step.title, step.hours_planned, step.deadline_on) for step in upcoming],
    )


async def _change_message(session: AsyncSession, row: NotificationModel, now: datetime) -> BotMessage | None:
    if row.event_id is None or now - row.scheduled_at >= schedule.CHANGE_NOTICE_WINDOW:
        return None
    event = await repository.get_event_row(session, row.event_id)
    if event is None:
        return None
    subject = event_subject(event.payload)
    if subject is None and event.step_id is not None:
        # An event about a step (a result, a missed deadline) is described by the step's title.
        step = await planning.get_step(session, event.step_id)
        subject = step.title if step else None
    outcome = await replanning.outcome_for_user(session, event, row.user_id)
    return messages.change_notice(event.type, subject, outcome)


async def _render(session: AsyncSession, row: NotificationModel, now: datetime) -> BotMessage | None:
    """The text to send, or ``None`` when the message is no longer true and must not go out."""
    kind = NotificationKind(row.kind)
    if kind in DEADLINE_KINDS:
        return await _deadline_message(session, row, kind, now)
    if kind is NotificationKind.WEEKLY_DIGEST:
        return await _digest_message(session, row, now)
    return await _change_message(session, row, now)


async def _send(row: NotificationModel, chat_id: int, message: BotMessage, gateway: TelegramGateway) -> Delivery:
    try:
        await gateway.send(chat_id, message)
    except TelegramDeliveryError as error:
        if not error.permanent:
            return Delivery.WAITING
        row.status = NotificationStatus.FAILED.value
        return Delivery.FAILED
    row.status = NotificationStatus.SENT.value
    return Delivery.SENT


async def deliver(
    session: AsyncSession, notification_id: uuid.UUID, gateway: TelegramGateway, now: datetime
) -> Delivery:
    """Sends one queued message. The row stays locked while sending, so two workers never send it twice."""
    row = await repository.take_pending_notification(session, notification_id)
    if row is None:
        return Delivery.SKIPPED
    chat_id = await accounts.get_telegram_chat_id(session, row.user_id)
    quiet_hours = (await get_settings(session, row.user_id)).quiet_hours
    if chat_id is not None and quiet_hours and quiet_hours.covers(now.astimezone(service_clock().tz).time()):
        return Delivery.WAITING
    message = await _render(session, row, now) if chat_id is not None else None
    if chat_id is None or message is None:
        row.status = NotificationStatus.CANCELLED.value
        return Delivery.CANCELLED
    outcome = await _send(row, chat_id, message, gateway)
    if outcome is Delivery.SENT:
        row.sent_at = now
    return outcome
