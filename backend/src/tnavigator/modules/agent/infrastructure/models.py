"""Tables owned by the agent module."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from tnavigator.db import Base, UpdatedAtMixin, one_of
from tnavigator.modules.agent.domain.values import ChatRole, RunTrigger


class AgentRunModel(UpdatedAtMixin, Base):
    """One run of the agent."""

    __tablename__ = "agent_runs"
    __table_args__ = (one_of("trigger", RunTrigger),)

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    goal_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("goals.id", ondelete="SET NULL"), index=True)
    trigger: Mapped[str] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(String(32))
    model: Mapped[str | None] = mapped_column(String(128))
    started_at: Mapped[datetime | None]
    finished_at: Mapped[datetime | None]
    tokens_in: Mapped[int | None]
    tokens_out: Mapped[int | None]
    error: Mapped[str | None] = mapped_column(Text)


class AgentRunStepModel(Base):
    """Stages and tool calls of a run, for debugging and metrics."""

    __tablename__ = "agent_run_steps"
    __table_args__ = (UniqueConstraint("run_id", "seq"),)

    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("agent_runs.id", ondelete="CASCADE"))
    seq: Mapped[int]
    stage: Mapped[str] = mapped_column(String(64))
    tool: Mapped[str | None] = mapped_column(String(128))
    input: Mapped[dict[str, Any] | None]
    output: Mapped[dict[str, Any] | None]
    error: Mapped[str | None] = mapped_column(Text)
    duration_ms: Mapped[int | None]


class ChatMessageModel(Base):
    """The chat panel."""

    __tablename__ = "chat_messages"
    __table_args__ = (one_of("role", ChatRole),)

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    goal_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("goals.id", ondelete="SET NULL"), index=True)
    role: Mapped[str] = mapped_column(String(16))
    content: Mapped[str] = mapped_column(Text)
    run_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("agent_runs.id", ondelete="SET NULL"))
