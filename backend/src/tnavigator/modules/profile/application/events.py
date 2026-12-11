"""News a person tells about themselves may change the plan, so it is reported as an event."""

import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession


async def report(session: AsyncSession, event_type: str, user_id: uuid.UUID, payload: dict[str, Any]) -> None:
    # Imported here: accompaniment reads the profile too, and the two interfaces must not import each other on load.
    from tnavigator.modules.accompaniment import interface as accompaniment  # noqa: PLC0415

    await accompaniment.record_event(
        session, type=event_type, origin=accompaniment.EventOrigin.USER, user_id=user_id, payload=payload
    )
