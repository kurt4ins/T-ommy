"""Public interface of the agent module.

Other modules import only from this file. Every function takes the caller's
``AsyncSession`` and takes part in the caller's transaction.

Stub: the signatures are the agreed contract, the bodies arrive with the
"agent" work. Change a signature only together with its callers.
"""

import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession

from tnavigator.modules.agent.domain.values import ChatRole, RunTrigger

__all__ = ["AgentRun", "ChatRole", "RunTrigger", "get_run", "start_run"]


@dataclass(frozen=True, slots=True)
class AgentRun:
    id: uuid.UUID
    user_id: uuid.UUID
    goal_id: uuid.UUID | None
    trigger: RunTrigger
    status: str
    started_at: datetime | None
    finished_at: datetime | None
    error: str | None


async def start_run(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    trigger: RunTrigger,
    goal_id: uuid.UUID | None = None,
    trigger_event_id: uuid.UUID | None = None,
) -> uuid.UUID:
    """Records a run and queues it for the worker. Returns the run id; the result comes later.

    The run starts only after the caller's transaction commits.
    """
    raise NotImplementedError


async def get_run(session: AsyncSession, run_id: uuid.UUID) -> AgentRun | None:
    raise NotImplementedError
