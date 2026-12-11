"""Queries to the agent's own tables."""

import uuid
from collections.abc import Sequence
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import ColumnElement, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from tnavigator.modules.agent.domain.values import ACTIVE_STATUSES, STEP_RESULT, RunStatus, RunTrigger
from tnavigator.modules.agent.infrastructure.models import AgentRunModel, AgentRunStepModel, ChatMessageModel


async def get_run(session: AsyncSession, run_id: uuid.UUID) -> AgentRunModel | None:
    return await session.get(AgentRunModel, run_id)


async def claim_run(
    session: AsyncSession, run_id: uuid.UUID, *, model: str | None, now: datetime
) -> AgentRunModel | None:
    """Takes a queued run into work. ``None`` when it is not queued: a repeated delivery does nothing."""
    claimed = await session.scalar(
        update(AgentRunModel)
        .where(AgentRunModel.id == run_id, AgentRunModel.status == RunStatus.QUEUED)
        .values(status=RunStatus.RUNNING, started_at=now, model=model)
        .returning(AgentRunModel.id)
    )
    if claimed is None:
        return None
    return await session.get(AgentRunModel, run_id, populate_existing=True)


async def finish_run(
    session: AsyncSession,
    run_id: uuid.UUID,
    *,
    status: RunStatus,
    now: datetime,
    error: str | None = None,
    tokens_in: int | None = None,
    tokens_out: int | None = None,
) -> bool:
    """Closes a run that is still open. ``False`` when somebody has closed it already."""
    closed = await session.scalar(
        update(AgentRunModel)
        .where(AgentRunModel.id == run_id, AgentRunModel.status.in_(ACTIVE_STATUSES))
        .values(status=status, finished_at=now, error=error, tokens_in=tokens_in, tokens_out=tokens_out)
        .returning(AgentRunModel.id)
    )
    return closed is not None


async def find_active_run(
    session: AsyncSession, user_id: uuid.UUID, triggers: Sequence[RunTrigger]
) -> AgentRunModel | None:
    return await session.scalar(
        select(AgentRunModel)
        .where(
            AgentRunModel.user_id == user_id,
            AgentRunModel.status.in_(ACTIVE_STATUSES),
            AgentRunModel.trigger.in_(triggers),
        )
        .order_by(AgentRunModel.created_at.desc())
        .limit(1)
    )


async def latest_run(
    session: AsyncSession, user_id: uuid.UUID, trigger: RunTrigger, *, status: RunStatus | None = None
) -> AgentRunModel | None:
    query = select(AgentRunModel).where(AgentRunModel.user_id == user_id, AgentRunModel.trigger == trigger)
    if status is not None:
        query = query.where(AgentRunModel.status == status)
    return await session.scalar(query.order_by(AgentRunModel.created_at.desc(), AgentRunModel.id).limit(1))


async def count_recent_runs(
    session: AsyncSession, user_id: uuid.UUID, triggers: Sequence[RunTrigger], within: timedelta
) -> int:
    """Runs created within the period, by the clock of the database that stamped them."""
    count = await session.scalar(
        select(func.count())
        .select_from(AgentRunModel)
        .where(
            AgentRunModel.user_id == user_id,
            AgentRunModel.trigger.in_(triggers),
            AgentRunModel.created_at >= func.now() - within,
        )
    )
    return count or 0


async def stale_run_ids(session: AsyncSession, older_than: timedelta) -> list[uuid.UUID]:
    """Open runs that were queued or started longer ago than a run may last."""
    return list(
        await session.scalars(
            select(AgentRunModel.id).where(
                AgentRunModel.status.in_(ACTIVE_STATUSES),
                func.coalesce(AgentRunModel.started_at, AgentRunModel.created_at) < func.now() - older_than,
            )
        )
    )


async def list_steps(session: AsyncSession, run_id: uuid.UUID) -> list[AgentRunStepModel]:
    return list(
        await session.scalars(
            select(AgentRunStepModel).where(AgentRunStepModel.run_id == run_id).order_by(AgentRunStepModel.seq)
        )
    )


async def list_stage_rows(session: AsyncSession, run_ids: Sequence[uuid.UUID]) -> list[AgentRunStepModel]:
    """Rows that open and close stages (no tool), plus the input and the result, for several runs at once."""
    if not run_ids:
        return []
    return list(
        await session.scalars(
            select(AgentRunStepModel)
            .where(AgentRunStepModel.run_id.in_(run_ids), AgentRunStepModel.tool.is_(None))
            .order_by(AgentRunStepModel.run_id, AgentRunStepModel.seq)
        )
    )


async def get_step(session: AsyncSession, run_id: uuid.UUID, stage: str) -> AgentRunStepModel | None:
    """The first row of the run with this stage name and no tool: the input or the result."""
    return await session.scalar(
        select(AgentRunStepModel)
        .where(AgentRunStepModel.run_id == run_id, AgentRunStepModel.stage == stage, AgentRunStepModel.tool.is_(None))
        .order_by(AgentRunStepModel.seq)
        .limit(1)
    )


async def result_of(session: AsyncSession, run_id: uuid.UUID) -> dict[str, Any] | None:
    row = await get_step(session, run_id, STEP_RESULT)
    return row.output if row else None


async def list_messages(
    session: AsyncSession, user_id: uuid.UUID, goal_id: uuid.UUID | None, *, limit: int
) -> list[ChatMessageModel]:
    """The latest messages of the dialog about this goal, oldest first. Messages without a goal belong to any."""
    about: ColumnElement[bool] = ChatMessageModel.goal_id.is_(None)
    if goal_id is not None:
        about = or_(about, ChatMessageModel.goal_id == goal_id)
    rows = await session.scalars(
        select(ChatMessageModel)
        .where(ChatMessageModel.user_id == user_id, about)
        .order_by(ChatMessageModel.created_at.desc(), ChatMessageModel.id.desc())
        .limit(limit)
    )
    return list(reversed(list(rows)))


async def first_message_of_run(session: AsyncSession, run_id: uuid.UUID, role: str) -> ChatMessageModel | None:
    return await session.scalar(
        select(ChatMessageModel)
        .where(ChatMessageModel.run_id == run_id, ChatMessageModel.role == role)
        .order_by(ChatMessageModel.created_at)
        .limit(1)
    )
