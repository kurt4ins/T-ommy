"""Writes the stages and tool calls of a run as they happen, so that the dialog panel can show progress.

Every row is committed at once in a short transaction of its own: the panel reads them while the run
is still going, and they stay for debugging when the run fails.
"""

import uuid
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from tnavigator.modules.agent.domain.values import Stage
from tnavigator.modules.agent.infrastructure.models import AgentRunStepModel

type SessionScope = Callable[[], AbstractAsyncContextManager[AsyncSession]]
"""Opens a unit of work that commits on success and rolls back on error."""

_MAX_TEXT = 4000


def clip(text: str | None) -> str | None:
    return text if text is None or len(text) <= _MAX_TEXT else text[:_MAX_TEXT] + "…"


class Recorder:
    def __init__(self, run_id: uuid.UUID, scope: SessionScope, *, first_seq: int = 1) -> None:
        self._run_id = run_id
        self._scope = scope
        self._seq = first_seq

    def next_seq(self) -> int:
        seq = self._seq
        self._seq += 1
        return seq

    async def _add(self, **values: Any) -> uuid.UUID:
        async with self._scope() as session:
            row = AgentRunStepModel(run_id=self._run_id, seq=self.next_seq(), **values)
            session.add(row)
            await session.flush()
            return row.id

    async def stage_started(self, stage: Stage) -> uuid.UUID:
        """A stage row without output is the stage in progress."""
        return await self._add(stage=stage.value)

    async def stage_finished(self, row_id: uuid.UUID, *, note: str | None, duration_ms: int) -> None:
        async with self._scope() as session:
            row = await session.get(AgentRunStepModel, row_id)
            if row is not None:
                row.output = {"note": clip(note)}
                row.duration_ms = duration_ms

    async def call(
        self,
        stage: Stage,
        tool: str,
        *,
        input: dict[str, Any] | None,  # noqa: A002 - mirrors the column name
        output: dict[str, Any] | None,
        error: str | None = None,
        duration_ms: int | None = None,
    ) -> None:
        await self._add(
            stage=stage.value, tool=tool, input=input, output=output, error=clip(error), duration_ms=duration_ms
        )
