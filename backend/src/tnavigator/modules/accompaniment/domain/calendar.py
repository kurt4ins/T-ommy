"""The calendar subscription: steps with deadlines as an iCalendar feed (RFC 5545)."""

import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

PRODUCT_ID = "-//T-Navigator//Plan//RU"
CALENDAR_NAME = "Т-Навигатор"
UID_DOMAIN = "tnavigator"
MAX_LINE_OCTETS = 75


@dataclass(frozen=True, slots=True)
class CalendarEntry:
    step_id: uuid.UUID
    title: str
    deadline_on: date
    is_done: bool
    description: str = ""


def event_uid(step_id: uuid.UUID) -> str:
    """Stable per step: when a deadline moves, the calendar replaces the event instead of adding a second one."""
    return f"step-{step_id}@{UID_DOMAIN}"


def escape_text(value: str) -> str:
    return (
        value.replace("\\", "\\\\")
        .replace(";", r"\;")
        .replace(",", "\\,")
        .replace("\r\n", "\\n")
        .replace("\n", "\\n")
        .replace("\r", "\\n")
    )


def fold(line: str) -> str:
    """Lines longer than 75 octets continue on the next line after a space. Characters are never split."""
    if len(line.encode()) <= MAX_LINE_OCTETS:
        return line
    parts: list[str] = []
    current = ""
    size = 0
    for char in line:
        char_size = len(char.encode())
        # Continuation lines start with a space that counts towards their length.
        limit = MAX_LINE_OCTETS if not parts else MAX_LINE_OCTETS - 1
        if size + char_size > limit:
            parts.append(current)
            current, size = "", 0
        current += char
        size += char_size
    parts.append(current)
    return "\r\n ".join(parts)


def _event_lines(entry: CalendarEntry, stamp: str) -> list[str]:
    summary = f"Сделано: {entry.title}" if entry.is_done else f"Дедлайн: {entry.title}"
    lines = [
        "BEGIN:VEVENT",
        f"UID:{event_uid(entry.step_id)}",
        f"DTSTAMP:{stamp}",
        f"DTSTART;VALUE=DATE:{entry.deadline_on:%Y%m%d}",
        f"DTEND;VALUE=DATE:{entry.deadline_on + timedelta(days=1):%Y%m%d}",
        f"SUMMARY:{escape_text(summary)}",
    ]
    if entry.description:
        lines.append(f"DESCRIPTION:{escape_text(entry.description)}")
    # An all-day deadline should not mark the whole day as busy.
    lines += ["TRANSP:TRANSPARENT", "STATUS:CONFIRMED", "END:VEVENT"]
    return lines


def build_feed(entries: Iterable[CalendarEntry], now: datetime) -> str:
    stamp = now.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        f"PRODID:{PRODUCT_ID}",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        f"X-WR-CALNAME:{escape_text(CALENDAR_NAME)}",
        # A hint only: how often a calendar really re-reads the feed is up to the calendar.
        "REFRESH-INTERVAL;VALUE=DURATION:PT1H",
        "X-PUBLISHED-TTL:PT1H",
    ]
    for entry in sorted(entries, key=lambda e: (e.deadline_on, str(e.step_id))):
        lines += _event_lines(entry, stamp)
    lines.append("END:VCALENDAR")
    return "\r\n".join(fold(line) for line in lines) + "\r\n"
