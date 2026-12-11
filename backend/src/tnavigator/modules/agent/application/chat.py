"""The dialog panel: the person's messages, the agent's answers and the run in progress."""

import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession

from tnavigator.modules.agent.application.runs import RunView, start_run, view_run, view_runs
from tnavigator.modules.agent.domain.errors import EmptyMessageError, MessageTooLongError
from tnavigator.modules.agent.domain.values import ACTIVE_STATUSES, ChatRole, RunTrigger
from tnavigator.modules.agent.infrastructure import repository
from tnavigator.modules.agent.infrastructure.models import ChatMessageModel
from tnavigator.modules.planning import interface as planning

MAX_MESSAGE_LENGTH = 2000
MESSAGES_SHOWN = 100


@dataclass(frozen=True, slots=True)
class ChatMessage:
    id: uuid.UUID
    role: ChatRole
    content: str
    run_id: uuid.UUID | None
    created_at: datetime
    proposal_version_id: uuid.UUID | None
    """Set when the answer comes with a version of the plan to confirm."""


@dataclass(frozen=True, slots=True)
class ChatState:
    messages: tuple[ChatMessage, ...]
    active_run: RunView | None


async def chat_state(session: AsyncSession, user_id: uuid.UUID) -> ChatState:
    goal = await planning.get_active_goal(session, user_id)
    rows = await repository.list_messages(session, user_id, goal.id if goal else None, limit=MESSAGES_SHOWN)
    answered = {m.run_id for m in rows if m.run_id is not None and m.role == ChatRole.ASSISTANT}
    runs = [run for run_id in answered if (run := await repository.get_run(session, run_id)) is not None]
    proposals = {view.id: view.proposal_version_ids for view in await view_runs(session, runs)}
    active = await repository.find_active_run(session, user_id, tuple(RunTrigger))
    return ChatState(
        messages=tuple(
            ChatMessage(
                id=m.id,
                role=ChatRole(m.role),
                content=m.content,
                run_id=m.run_id,
                created_at=m.created_at,
                proposal_version_id=next(iter(proposals.get(m.run_id, ())), None)
                if m.run_id and m.role == ChatRole.ASSISTANT
                else None,
            )
            for m in rows
        ),
        active_run=await view_run(session, active) if active and active.status in ACTIVE_STATUSES else None,
    )


async def send_message(session: AsyncSession, user_id: uuid.UUID, content: str) -> uuid.UUID:
    """Stores the person's message and starts the run that answers it. Returns the id of the run."""
    text = content.strip()
    if not text:
        raise EmptyMessageError
    if len(text) > MAX_MESSAGE_LENGTH:
        raise MessageTooLongError
    run = await start_run(session, user_id=user_id, trigger=RunTrigger.CHAT)
    session.add(ChatMessageModel(user_id=user_id, goal_id=run.goal_id, role=ChatRole.USER, content=text, run_id=run.id))
    await session.flush()
    return run.id
