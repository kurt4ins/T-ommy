"""The hard rule "dates, scores, hours and benefits come only from tools", checked by code.

Everything the tools returned during a run goes into a ledger. Before a text written by the model
reaches the person, every number and every date in it must be found in the ledger. A text that
fails is sent back to the model once and is replaced by words written by code if it fails again.
"""

import re
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

MONTHS = {
    "января": 1, "февраля": 2, "марта": 3, "апреля": 4, "мая": 5, "июня": 6,
    "июля": 7, "августа": 8, "сентября": 9, "октября": 10, "ноября": 11, "декабря": 12,
}  # fmt: skip

_ISO_DATE = re.compile(r"(?<!\d)(\d{4})-(\d{2})-(\d{2})(?!\d)")
_DOTTED_DATE = re.compile(r"(?<![\d.])(\d{1,2})\.(\d{1,2})(?:\.(\d{4}|\d{2}))?(?!\d|\.\d)")
_WORDY_DATE = re.compile(rf"(?<!\d)(\d{{1,2}})\s+({'|'.join(MONTHS)})(?:\s+(\d{{4}}))?", re.IGNORECASE)
_THOUSANDS = re.compile(r"(?<![\d.,])\d{1,3}(?:[   ]\d{3})+(?!\d)")
_NUMBER = re.compile(r"\d+(?:[.,]\d+)?")
_LIST_MARKER = re.compile(r"^\s*\d+[.)]\s", re.MULTILINE)
_NO_EXAMS = re.compile(r"\bБВИ\b|без\s+вступительных|без\s+экзаменов", re.IGNORECASE)
_UUID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}(?::\d+)?", re.IGNORECASE)
_PERCENT_SHARE_MAX = 1.0
_FIELD_NAME = re.compile(r"\b[a-z]+(?:_[a-z]+)+\b")
_URL = re.compile(r"\bhttps?://\S+|\b[\w.-]+\.(?:ru|com|org|online)/\S*", re.IGNORECASE)
_JARGON: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\b(?:None|null|true|false)\b"), "служебное значение «{}»"),
    (re.compile(r"[её]мкост\w*", re.IGNORECASE), "служебное слово «{}»: скажи «у тебя N часов в неделю»"),
    (re.compile(r"(?<![\d.,])(?:0\.\d+|1\.0+)(?!\d|[.,]\d)"), "доля «{}»: скажи в процентах или словами"),
    (re.compile(r"\bденьги:?\s+0\b", re.IGNORECASE), "«{}»: скажи «бесплатно»"),
    (re.compile(r"(?<![\d.,])0\s+час\w*", re.IGNORECASE), "«{}»: если часы неизвестны, так и скажи"),
)
_TWO_DIGIT_YEAR = 100
OUTCOME_NO_EXAMS = "admission_without_exams"


def _canonical(number: float) -> str:
    return str(int(number)) if float(number).is_integer() else str(round(float(number), 2)).rstrip("0").rstrip(".")


def _parse(token: str) -> str:
    return _canonical(float(token.replace(",", ".")))


@dataclass(slots=True)
class FactLedger:
    """Numbers and dates the tools returned in this run, plus what the person wrote themselves."""

    numbers: set[str] = field(default_factory=set)
    dates: set[tuple[int, int]] = field(default_factory=set)
    """(day, month) pairs; the year is checked against ``numbers``."""
    outcome_types: set[str] = field(default_factory=set)
    field_names: set[str] = field(default_factory=set)
    """Keys of the tool results: a text that names them was copied from a result, not written for a person."""

    def add(self, value: Any) -> None:
        """Takes in a tool result: any JSON-like value."""
        if isinstance(value, bool) or value is None:
            return
        if isinstance(value, int | float):
            self.numbers.add(_canonical(value))
            if isinstance(value, float) and 0 <= value <= _PERCENT_SHARE_MAX:
                # A share is told to people as a percentage.
                self.numbers.add(_canonical(round(value * 100)))
        elif isinstance(value, str):
            # The digits of an identifier are not a fact about the world.
            if not _UUID.fullmatch(value):
                self.add_text(value)
        elif isinstance(value, Mapping):
            for key, item in value.items():
                self.field_names.add(str(key))
                if key == "type" and isinstance(item, str):
                    self.outcome_types.add(item)
                self.add(item)
        elif isinstance(value, Sequence):
            for item in value:
                self.add(item)

    def add_text(self, text: str) -> None:
        """Takes in free text: a string of a tool result or the person's own message."""
        rest = self._take_dates(text, remember=True)
        for token in _THOUSANDS.findall(rest):
            self.numbers.add(_parse(re.sub(r"\s", "", token)))
        for token in _NUMBER.findall(_THOUSANDS.sub(" ", rest)):
            self.numbers.add(_parse(token))

    def _take_dates(self, text: str, *, remember: bool, unknown: list[str] | None = None) -> str:
        """Finds dates in ``text`` and returns the text without them."""

        def seen(day: int, month: int, year: int | None, shown: str) -> None:
            if remember:
                self.dates.add((day, month))
                if year is not None:
                    self.numbers.add(str(year))
            elif unknown is not None and ((day, month) not in self.dates or (year and str(year) not in self.numbers)):
                unknown.append(f"дата {shown}")

        def iso(match: re.Match[str]) -> str:
            seen(int(match[3]), int(match[2]), int(match[1]), match[0])
            return " "

        def dotted(match: re.Match[str]) -> str:
            day, month = int(match[1]), int(match[2])
            if not (1 <= day <= 31 and 1 <= month <= 12):  # noqa: PLR2004 - a decimal like 7.5, not a date
                return match[0]
            year = int(match[3]) if match[3] else None
            if year is not None and year < _TWO_DIGIT_YEAR:
                year += 2000
            if year is None:
                # "7.5" is either the seventh of May or seven and a half: known as a number is enough.
                decimal = _parse(match[0])
                if remember:
                    self.numbers.add(decimal)
                elif decimal in self.numbers:
                    return " "
            seen(day, month, year, match[0])
            return " "

        def wordy(match: re.Match[str]) -> str:
            seen(int(match[1]), MONTHS[match[2].lower()], int(match[3]) if match[3] else None, match[0])
            return " "

        text = _ISO_DATE.sub(iso, text)
        text = _WORDY_DATE.sub(wordy, text)
        return _DOTTED_DATE.sub(dotted, text)

    def violations(self, text: str) -> list[str]:
        """Numbers, dates and admission benefits in ``text`` that no tool returned. Empty when the text is clean."""
        found: list[str] = []
        rest = _LIST_MARKER.sub(" ", text)
        rest = self._take_dates(rest, remember=False, unknown=found)
        for token in _THOUSANDS.findall(rest):
            if _parse(re.sub(r"\s", "", token)) not in self.numbers:
                found.append(f"число {token}")
        for token in _NUMBER.findall(_THOUSANDS.sub(" ", rest)):
            if _parse(token) not in self.numbers:
                found.append(f"число {token}")
        if _NO_EXAMS.search(text) and OUTCOME_NO_EXAMS not in self.outcome_types:
            found.append("льгота «без вступительных испытаний»")
        return list(dict.fromkeys(found))


def jargon(text: str, field_names: Collection[str] = ()) -> list[str]:
    """Words a person should not read: field names, raw shares, zeros instead of "free" or "unknown".

    The model copies tool output into its text when it has nothing better to say; such a text is
    sent back to be written in plain words, like a text with a made-up number.
    """
    words = _URL.sub(" ", text)  # a link is copied as it is, underscores and all
    found = [f"служебное имя «{name}»" for name in _FIELD_NAME.findall(words) if name in field_names]
    found += [hint.format(match.group(0)) for pattern, hint in _JARGON for match in pattern.finditer(words)]
    return list(dict.fromkeys(found))
