"""Public interface of the agent module.

Other modules import only from this file. Every function takes the caller's
``AsyncSession`` and takes part in the caller's transaction.
"""

import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession

from tnavigator.modules.agent.domain.errors import RunInProgressError, RunLimitError
from tnavigator.modules.agent.domain.values import ChatRole, RunStatus, RunTrigger, Stage

__all__ = [
    "AgentRun",
    "ChatRole",
    "RunInProgressError",
    "RunLimitError",
    "RunStatus",
    "RunTrigger",
    "Stage",
    "get_run",
    "start_run",
]


@dataclass(frozen=True, slots=True)
class AgentRun:
    id: uuid.UUID
    user_id: uuid.UUID
    goal_id: uuid.UUID | None
    trigger: RunTrigger
    status: str
    """A value of ``RunStatus``: queued, running, succeeded, failed or limit_exceeded."""
    started_at: datetime | None
    finished_at: datetime | None
    error: str | None
    """A short code of the reason when there is no result, for example ``model_unavailable``."""
    current_stage: Stage | None = None
    completed_stages: tuple[Stage, ...] = ()
    message: str | None = None
    """The run's words for the person: the explanation, or the honest line when there is no result."""
    proposal_version_ids: tuple[uuid.UUID, ...] = ()


async def start_run(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    trigger: RunTrigger,
    goal_id: uuid.UUID | None = None,
    trigger_event_id: uuid.UUID | None = None,
) -> uuid.UUID:
    """Records a run and queues it for the worker. Returns the run id; the result comes later.

    The run starts only after the caller's transaction commits, and never if it rolls back.

    ``replan`` is for the handler of an event: call it after ``planning.replan`` stored a version
    (``proposed`` or ``auto_applied``) with the same ``trigger_event_id``. The agent finds that
    version, checks it, writes its summary and puts the explanation into the dialog. Such a run
    is not counted against the person and never raises the two errors below.

    ``build``, ``chat`` and ``suggest_goals`` are started by the person: one at a time
    (``RunInProgressError``) and a limited number a day (``RunLimitError``). A chat run answers
    the latest message of the person, so start it through ``POST /api/agent/chat``.
    """
    from tnavigator.modules.agent.application import runs  # noqa: PLC0415 - keeps the interface light

    run = await runs.start_run(
        session, user_id=user_id, trigger=trigger, goal_id=goal_id, trigger_event_id=trigger_event_id
    )
    return run.id


async def get_run(session: AsyncSession, run_id: uuid.UUID) -> AgentRun | None:
    from tnavigator.modules.agent.application import runs  # noqa: PLC0415
    from tnavigator.modules.agent.infrastructure import repository  # noqa: PLC0415

    row = await repository.get_run(session, run_id)
    if row is None:
        return None
    view = await runs.view_run(session, row)
    return AgentRun(
        id=view.id,
        user_id=view.user_id,
        goal_id=view.goal_id,
        trigger=view.trigger,
        status=view.status.value,
        started_at=view.started_at,
        finished_at=view.finished_at,
        error=view.error,
        current_stage=view.current_stage,
        completed_stages=view.completed_stages,
        message=view.message,
        proposal_version_ids=view.proposal_version_ids,
    )
