"""Stand-ins for what accompaniment depends on and tests must not reach: planning and Telegram.

Planning's interface is filled in by other work. Steps are real rows (events and notifications
point at them) and are served from memory through the functions planning declares, with the
behaviour planning agreed on: a repeated mark returns ``False``, a finished step cannot be reopened.
"""

import uuid
from collections.abc import AsyncGenerator, Sequence
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest
from aiogram import Bot
from aiogram.client.session.base import BaseSession
from aiogram.exceptions import TelegramForbiddenError, TelegramNetworkError
from aiogram.methods import AnswerCallbackQuery, EditMessageText, SendMessage, TelegramMethod
from aiogram.methods.base import TelegramType
from aiogram.types import Chat, Message
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from tnavigator.errors import ConflictError
from tnavigator.modules.accompaniment.application.telegram import TelegramDeliveryError
from tnavigator.modules.accompaniment.domain.messages import BotMessage
from tnavigator.modules.planning import interface as planning
from tnavigator.modules.planning.infrastructure.models import GoalModel, PlanModel, StepModel

FINISHED = frozenset({planning.StepStatus.DONE})


class FakePlanning:
    def __init__(self) -> None:
        self.steps: dict[uuid.UUID, planning.PlanStep] = {}
        self.owners: dict[uuid.UUID, uuid.UUID] = {}
        self.results: dict[uuid.UUID, dict[str, Any] | None] = {}
        self.feedback: dict[uuid.UUID, planning.StepFeedback] = {}
        self.affected_plan_ids: list[uuid.UUID] = []
        self.replans: list[tuple[uuid.UUID, planning.ReplanEvent]] = []

    def install(self, monkeypatch: pytest.MonkeyPatch) -> None:
        for name in (
            "get_accepted_version",
            "get_step",
            "get_plan_owner",
            "find_plan_ids_affected_by",
            "set_step_status",
            "replan",
        ):
            monkeypatch.setattr(planning, name, getattr(self, name))

    async def _plan_id(self, session: AsyncSession, user_id: uuid.UUID) -> uuid.UUID:
        existing = await session.scalar(
            select(PlanModel.id).join(GoalModel, GoalModel.id == PlanModel.goal_id).where(GoalModel.user_id == user_id)
        )
        if existing is not None:
            return existing
        goal = GoalModel(user_id=user_id, type=planning.GoalType.UNIVERSITY.value, title="Поступить в вуз")
        session.add(goal)
        await session.flush()
        plan = PlanModel(goal_id=goal.id)
        session.add(plan)
        await session.flush()
        return plan.id

    async def add_step(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        title: str = "Олимпиада «Высшая проба»",
        *,
        deadline_on: date | None = None,
        status: planning.StepStatus = planning.StepStatus.PLANNED,
        week_start: date | None = None,
        week_end: date | None = None,
        hours_planned: int = 6,
        opportunity_id: uuid.UUID | None = None,
    ) -> planning.PlanStep:
        plan_id = await self._plan_id(session, user_id)
        row = StepModel(plan_id=plan_id, kind="olympiad", title=title, status=status.value)
        session.add(row)
        await session.commit()
        start = week_start or (deadline_on - timedelta(days=6) if deadline_on else date(2026, 1, 5))
        step = planning.PlanStep(
            id=row.id,
            plan_id=plan_id,
            opportunity_id=opportunity_id,
            kind="olympiad",
            title=title,
            status=status,
            week_start=start,
            week_end=week_end or deadline_on or start + timedelta(days=6),
            deadline_on=deadline_on,
            hours_planned=hours_planned,
            priority=1,
            serves_variant_ids=(),
        )
        self.steps[step.id] = step
        self.owners[plan_id] = user_id
        return step

    def change(self, step_id: uuid.UUID, **changes: Any) -> None:
        self.steps[step_id] = replace(self.steps[step_id], **changes)

    async def get_accepted_version(self, session: AsyncSession, user_id: uuid.UUID) -> planning.PlanVersion | None:
        plan_ids = [plan_id for plan_id, owner in self.owners.items() if owner == user_id]
        if not plan_ids:
            return None
        return planning.PlanVersion(
            id=uuid.uuid5(uuid.NAMESPACE_OID, str(plan_ids[0])),
            plan_id=plan_ids[0],
            goal_id=uuid.uuid4(),
            number=1,
            strategy=planning.Strategy.COMBINED,
            status=planning.PlanVersionStatus.ACCEPTED,
            feasibility=planning.Feasibility.CONFIRMED,
            summary=None,
            metrics=None,
            steps=tuple(step for step in self.steps.values() if step.plan_id == plan_ids[0]),
            edges=(),
        )

    async def get_step(self, session: AsyncSession, step_id: uuid.UUID) -> planning.PlanStep | None:
        return self.steps.get(step_id)

    async def get_plan_owner(self, session: AsyncSession, plan_id: uuid.UUID) -> uuid.UUID | None:
        return self.owners.get(plan_id)

    async def find_plan_ids_affected_by(
        self,
        session: AsyncSession,
        *,
        opportunity_ids: Sequence[uuid.UUID] = (),
        program_ids: Sequence[uuid.UUID] = (),
    ) -> list[uuid.UUID]:
        wanted = set(opportunity_ids)
        by_step = {step.plan_id for step in self.steps.values() if step.opportunity_id in wanted}
        return sorted(by_step.union(self.affected_plan_ids if program_ids else ()), key=str)

    async def set_step_status(
        self,
        session: AsyncSession,
        step_id: uuid.UUID,
        status: planning.StepStatus,
        *,
        result: dict[str, Any] | None = None,
        actual_hours: int | None = None,
        feedback: planning.StepFeedback | None = None,
    ) -> bool:
        step = self.steps[step_id]
        if feedback is not None:
            self.feedback[step_id] = feedback
        if step.status in FINISHED and status is not step.status:
            raise ConflictError("Шаг уже выполнен")
        if step.status in FINISHED and result is not None and result != self.results.get(step_id):
            raise ConflictError("Результат уже записан")
        if status is step.status and (result is None or result == self.results.get(step_id)):
            return False
        self.change(step_id, status=status)
        self.results[step_id] = result
        return True

    async def replan(
        self, session: AsyncSession, plan_id: uuid.UUID, event: planning.ReplanEvent, **_: Any
    ) -> planning.ReplanOutcome:
        """The rebuild itself is planning's work and is tested there: here it only records that it was asked."""
        self.replans.append((plan_id, event))
        return planning.ReplanOutcome(planning.ReplanResolution.NO_CHANGE, None, ())


class FakeGateway:
    """Collects what would have been sent. ``fail_with`` makes the next sends fail."""

    def __init__(self) -> None:
        self.sent: list[tuple[int, BotMessage]] = []
        self.fail_with: TelegramDeliveryError | None = None

    async def send(self, chat_id: int, message: BotMessage) -> None:
        if self.fail_with is not None:
            raise self.fail_with
        self.sent.append((chat_id, message))

    @property
    def texts(self) -> list[str]:
        return [message.text for _, message in self.sent]


class FakeTelegramSession(BaseSession):
    """Replaces aiogram's HTTP transport: requests to the Bot API are recorded, none leaves the process."""

    def __init__(self) -> None:
        super().__init__()
        self.requests: list[TelegramMethod[Any]] = []
        self.forbid = False
        self.offline = False

    async def close(self) -> None:
        pass

    async def make_request(
        self,
        bot: Bot,
        method: TelegramMethod[TelegramType],
        timeout: int | None = None,  # noqa: ASYNC109 - the signature is aiogram's
    ) -> TelegramType:
        if self.offline:
            raise TelegramNetworkError(method=method, message="no network in tests")
        if self.forbid:
            raise TelegramForbiddenError(method=method, message="Forbidden: bot was blocked by the user")
        self.requests.append(method)
        result: Any = True
        if isinstance(method, SendMessage | EditMessageText):
            result = Message(
                message_id=len(self.requests),
                date=datetime.now(UTC),
                chat=Chat(id=int(method.chat_id or 0), type="private"),
                text=method.text,
            )
        return result  # type: ignore[no-any-return]

    async def stream_content(
        self,
        url: str,
        headers: dict[str, Any] | None = None,
        timeout: int = 30,  # noqa: ASYNC109 - the signature is aiogram's
        chunk_size: int = 65536,
        raise_for_status: bool = True,
    ) -> AsyncGenerator[bytes]:
        raise NotImplementedError
        yield b""

    def of_type[T: TelegramMethod[Any]](self, kind: type[T]) -> list[T]:
        return [request for request in self.requests if isinstance(request, kind)]


__all__ = [
    "AnswerCallbackQuery",
    "EditMessageText",
    "FakeGateway",
    "FakePlanning",
    "FakeTelegramSession",
    "SendMessage",
]
