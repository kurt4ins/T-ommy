"""Quiet hours: a daily window in which the bot stays silent. Messages wait until it ends."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import time

from tnavigator.errors import InvalidInputError

# Applied until the person saves their own settings: a school student should not be woken by a bot.
DEFAULT_FROM = time(22, 0)
DEFAULT_TO = time(8, 0)


class InvalidQuietHoursError(InvalidInputError):
    code = "invalid_quiet_hours"
    detail = "Укажи тихие часы в формате ЧЧ:ММ, начало и конец не должны совпадать"


@dataclass(frozen=True, slots=True)
class QuietHours:
    start: time
    end: time

    def covers(self, moment: time) -> bool:
        """The window may cross midnight: 22:00-08:00 covers 23:30 and 07:59, not 08:00."""
        if self.start < self.end:
            return self.start <= moment < self.end
        return moment >= self.start or moment < self.end

    def as_json(self) -> dict[str, str]:
        return {"from": self.start.strftime("%H:%M"), "to": self.end.strftime("%H:%M")}


DEFAULT_QUIET_HOURS = QuietHours(DEFAULT_FROM, DEFAULT_TO)


def _parse_time(value: object) -> time:
    if not isinstance(value, str):
        raise InvalidQuietHoursError
    hours, _, minutes = value.partition(":")
    if not (len(hours) == 2 and len(minutes) == 2 and hours.isdigit() and minutes.isdigit()):  # noqa: PLR2004
        raise InvalidQuietHoursError
    try:
        return time(int(hours), int(minutes))
    except ValueError:
        raise InvalidQuietHoursError from None


def parse(start: object, end: object) -> QuietHours:
    window = QuietHours(_parse_time(start), _parse_time(end))
    if window.start == window.end:
        raise InvalidQuietHoursError
    return window


def from_json(stored: Mapping[str, object] | None) -> QuietHours | None:
    """Reads the stored form. A value that does not parse means "no quiet hours" rather than a failed reminder."""
    if not stored:
        return None
    try:
        return parse(stored.get("from"), stored.get("to"))
    except InvalidQuietHoursError:
        return None
