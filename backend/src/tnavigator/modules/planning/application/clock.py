"""The current date and time for planning. Kept in one place so that tests can set "today"."""

from datetime import UTC, date, datetime


def now() -> datetime:
    return datetime.now(UTC)


def today() -> date:
    return now().date()
