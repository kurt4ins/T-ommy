"""An event: something that happened and may require the plan to be rebuilt."""

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from tnavigator.errors import InvalidInputError

MAX_EVENT_TYPE_LENGTH = 32


class InvalidEventTypeError(InvalidInputError):
    code = "invalid_event_type"
    detail = f"Тип события: латинские буквы, цифры и подчёркивания, не длиннее {MAX_EVENT_TYPE_LENGTH} символов"


@dataclass(frozen=True, slots=True)
class Event:
    id: uuid.UUID
    type: str
    origin: str
    user_id: uuid.UUID | None
    opportunity_id: uuid.UUID | None
    program_id: uuid.UUID | None
    step_id: uuid.UUID | None
    payload: dict[str, Any]
    created_at: datetime
    processed_at: datetime | None


def clean_event_type(value: str) -> str:
    """The list of types is open, but a type is still a short identifier."""
    cleaned = str(value).strip()
    if not cleaned or len(cleaned) > MAX_EVENT_TYPE_LENGTH or not cleaned.replace("_", "a").isascii():
        raise InvalidEventTypeError
    if not cleaned.replace("_", "a").isalnum():
        raise InvalidEventTypeError
    return cleaned
