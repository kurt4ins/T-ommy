"""When to remind. Pure rules: given the steps of a plan and the current moment, which messages are due.

The service has no per-person time zone, so "10 in the morning" is taken in one zone for everybody.
"""

import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from tnavigator.modules.accompaniment.domain.values import NotificationKind

WEEK_AHEAD = timedelta(days=7)
DAY_AHEAD = timedelta(days=1)
DIGEST_WINDOW = timedelta(days=1)
CHANGE_NOTICE_WINDOW = timedelta(days=7)
MONDAY = 0


@dataclass(frozen=True, slots=True)
class StepDeadline:
    step_id: uuid.UUID
    deadline_on: date | None
    is_open: bool
    """Planned or in progress: the person has not said how it ended."""


@dataclass(frozen=True, slots=True)
class Reminder:
    kind: NotificationKind
    step_id: uuid.UUID | None
    scheduled_at: datetime


@dataclass(frozen=True, slots=True)
class Clock:
    """The zone reminders are sent in and the local hour of the daily send."""

    tz: ZoneInfo
    send_hour: int

    def at_send_hour(self, day: date) -> datetime:
        return datetime.combine(day, time(self.send_hour), tzinfo=self.tz)

    def start_of(self, day: date) -> datetime:
        return datetime.combine(day, time(0), tzinfo=self.tz)

    def today(self, now: datetime) -> date:
        return now.astimezone(self.tz).date()


def reminder_moment(kind: NotificationKind, deadline_on: date, clock: Clock) -> datetime | None:
    """The moment a deadline message of this kind is due, or ``None`` for kinds not tied to a deadline."""
    if kind is NotificationKind.DEADLINE_7D:
        return clock.at_send_hour(deadline_on - WEEK_AHEAD)
    if kind is NotificationKind.DEADLINE_1D:
        return clock.at_send_hour(deadline_on - DAY_AHEAD)
    if kind is NotificationKind.RESULT_REQUEST:
        return clock.at_send_hour(deadline_on + DAY_AHEAD)
    return None


def is_still_relevant(kind: NotificationKind, deadline_on: date, now: datetime, clock: Clock) -> bool:
    """ "7 days left" is wrong once "tomorrow" is due; "tomorrow" is wrong once the deadline day is over."""
    moment = reminder_moment(kind, deadline_on, clock)
    if moment is None or now < moment:
        return False
    if kind is NotificationKind.DEADLINE_7D:
        return now < clock.at_send_hour(deadline_on - DAY_AHEAD)
    if kind is NotificationKind.DEADLINE_1D:
        return now < clock.start_of(deadline_on + DAY_AHEAD)
    return True


def due_deadline_reminders(
    steps: Iterable[StepDeadline], now: datetime, clock: Clock, *, deadline_reminders: bool = True
) -> list[Reminder]:
    """Messages about deadlines that should be out by ``now`` and still make sense.

    The question "how did it go" after a deadline is asked even with reminders turned off:
    it is how progress gets recorded.
    """
    kinds = [NotificationKind.RESULT_REQUEST]
    if deadline_reminders:
        kinds = [NotificationKind.DEADLINE_7D, NotificationKind.DEADLINE_1D, NotificationKind.RESULT_REQUEST]
    due = []
    for step in steps:
        if not step.is_open or step.deadline_on is None:
            continue
        for kind in kinds:
            if is_still_relevant(kind, step.deadline_on, now, clock):
                moment = reminder_moment(kind, step.deadline_on, clock)
                assert moment is not None  # noqa: S101 - relevant kinds always have a moment
                due.append(Reminder(kind=kind, step_id=step.step_id, scheduled_at=moment))
    return due


def week_start(day: date) -> date:
    return day - timedelta(days=day.weekday())


def due_digest(now: datetime, clock: Clock) -> Reminder | None:
    """The weekly digest goes out on Monday morning and is not sent late after a day."""
    moment = clock.at_send_hour(week_start(clock.today(now)))
    if moment <= now < moment + DIGEST_WINDOW:
        return Reminder(kind=NotificationKind.WEEKLY_DIGEST, step_id=None, scheduled_at=moment)
    return None


def is_missed(step: StepDeadline, now: datetime, clock: Clock, *, grace_days: int) -> bool:
    """A deadline counts as missed when the step is still open ``grace_days`` full days after it.

    The grace gives the person time to answer the bot's question before the plan is rebuilt.
    """
    if not step.is_open or step.deadline_on is None:
        return False
    return clock.today(now) > step.deadline_on + timedelta(days=grace_days)
