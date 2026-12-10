"""Public interface of the accompaniment module.

Other modules import only from this file. Every function takes the caller's
``AsyncSession`` and takes part in the caller's transaction.

Stub: the signatures are the agreed contract, the bodies arrive with the
"profile and accompaniment" and "events and quality" work. Change a signature
only together with its callers.
"""

import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from tnavigator.modules.accompaniment.domain.values import (
    EventOrigin,
    EventType,
    ImpactResolution,
    NotificationKind,
)

__all__ = ["EventOrigin", "EventType", "ImpactResolution", "NotificationKind", "record_event"]


async def record_event(
    session: AsyncSession,
    *,
    type: EventType | str,  # noqa: A002 - mirrors the column name
    origin: EventOrigin,
    user_id: uuid.UUID | None = None,
    opportunity_id: uuid.UUID | None = None,
    program_id: uuid.UUID | None = None,
    step_id: uuid.UUID | None = None,
    payload: dict[str, Any] | None = None,
) -> uuid.UUID:
    """Records something that may trigger a rebuild of plans and returns the event id.

    The event is written together with an outbox row in the caller's transaction,
    so it is processed if and only if the caller commits.
    """
    raise NotImplementedError
