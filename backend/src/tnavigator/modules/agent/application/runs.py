"""The life of a run: recorded and queued, taken by the worker, walked through the graph, stored or refused."""

import asyncio
import logging
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session

from tnavigator.config import Settings, get_settings
from tnavigator.errors import AppError
from tnavigator.modules.accompaniment import interface as accompaniment
from tnavigator.modules.agent.application import clock, reactions
from tnavigator.modules.agent.application.graph import graph_for
from tnavigator.modules.agent.application.loop import SYSTEM_PROMPT
from tnavigator.modules.agent.application.ports import ChatModel
from tnavigator.modules.agent.application.recorder import Recorder, SessionScope
from tnavigator.modules.agent.application.runtime import Runtime
from tnavigator.modules.agent.application.tools import ToolInputError, goal_arguments, price_of_goal
from tnavigator.modules.agent.domain.errors import GoalUnreachableError, RunInProgressError, RunLimitError
from tnavigator.modules.agent.domain.limits import RunFailedError, RunLimits
from tnavigator.modules.agent.domain.texts import failure_text
from tnavigator.modules.agent.domain.values import (
    STEP_INPUT,
    STEP_RESULT,
    USER_TRIGGERS,
    ChatRole,
    FailureCode,
    RunStatus,
    RunTrigger,
    Stage,
)
from tnavigator.modules.agent.infrastructure import repository
from tnavigator.modules.agent.infrastructure.models import AgentRunModel, AgentRunStepModel, ChatMessageModel
from tnavigator.modules.catalog import interface as catalog
from tnavigator.modules.planning import interface as planning

logger = logging.getLogger(__name__)

HISTORY_MESSAGES = 6
STALE_GRACE_SECONDS = 120
_STAGES = frozenset(stage.value for stage in Stage)
_dispatching: set[asyncio.Task[None]] = set()


def limits_from(settings: Settings) -> RunLimits:
    return RunLimits(
        max_model_calls=settings.agent_max_model_calls,
        max_tokens=settings.agent_max_tokens,
        max_seconds=settings.agent_max_seconds,
        stage_max_steps=settings.agent_stage_max_steps,
        repair_attempts=settings.agent_repair_attempts,
    )


# --- starting -----------------------------------------------------------------------------------------


async def _dispatch(run_id: uuid.UUID) -> None:
    from tnavigator.modules.agent.infrastructure import tasks  # noqa: PLC0415 - tasks import this file

    try:
        await tasks.execute_run.kiq(str(run_id))
    except Exception:
        # The run stays queued and is closed as lost by the periodic task: the person is not left waiting forever.
        logger.exception("Could not queue agent run %s", run_id)


def _queue_after_commit(session: AsyncSession, run_id: uuid.UUID) -> None:
    """The worker must not see the run before the caller's data is there, and never if the caller rolls back."""

    def send(_: Session) -> None:
        task = asyncio.get_running_loop().create_task(_dispatch(run_id))
        _dispatching.add(task)
        task.add_done_callback(_dispatching.discard)

    event.listen(session.sync_session, "after_commit", send, once=True)


async def start_run(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    trigger: RunTrigger,
    goal_id: uuid.UUID | None = None,
    trigger_event_id: uuid.UUID | None = None,
) -> AgentRunModel:
    """Records a run and queues it for after the caller's commit.

    A person has one run of their own at a time and a daily number of them. A rebuild after an event
    is started by the system and is not counted against the person.
    """
    settings = get_settings()
    if trigger in USER_TRIGGERS:
        if await repository.find_active_run(session, user_id, tuple(USER_TRIGGERS)) is not None:
            raise RunInProgressError
        started = await repository.count_recent_runs(session, user_id, tuple(USER_TRIGGERS), timedelta(days=1))
        if started >= settings.agent_runs_per_day:
            raise RunLimitError
    if trigger is RunTrigger.BUILD and (reasons := await planning.unreachable_goal(session, user_id)):
        # The planning rules would refuse every variant: the person hears what stands in the way at once,
        # instead of a minute of stages and a refusal without a reason.
        raise GoalUnreachableError(reasons)
    if goal_id is None:
        goal = await planning.get_active_goal(session, user_id)
        goal_id = goal.id if goal else None
    run = AgentRunModel(user_id=user_id, goal_id=goal_id, trigger=trigger, status=RunStatus.QUEUED)
    session.add(run)
    await session.flush()
    session.add(
        AgentRunStepModel(
            run_id=run.id,
            seq=0,
            stage=STEP_INPUT,
            input={"trigger_event_id": str(trigger_event_id) if trigger_event_id else None},
        )
    )
    await session.flush()
    _queue_after_commit(session, run.id)
    return run


# --- running ------------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class _Claimed:
    run_id: uuid.UUID
    user_id: uuid.UUID
    goal_id: uuid.UUID | None
    trigger: RunTrigger
    inputs: dict[str, Any]


async def _claim(run_id: uuid.UUID, model: ChatModel | None, scope: SessionScope) -> _Claimed | None:
    async with scope() as session:
        run = await repository.claim_run(session, run_id, model=model.name if model else None, now=clock.now())
        if run is None:
            return None
        started_with = await repository.get_step(session, run_id, STEP_INPUT)
        inputs: dict[str, Any] = dict(started_with.input or {}) if started_with else {}
        if run.trigger == RunTrigger.CHAT:
            asked = await repository.first_message_of_run(session, run_id, ChatRole.USER)
            earlier = await repository.list_messages(session, run.user_id, run.goal_id, limit=HISTORY_MESSAGES + 1)
            inputs["message"] = asked.content if asked else ""
            inputs["history"] = [
                {"role": m.role, "content": m.content} for m in earlier if asked is None or m.id != asked.id
            ][-HISTORY_MESSAGES:]
        return _Claimed(run.id, run.user_id, run.goal_id, RunTrigger(run.trigger), inputs)


async def _goal_title(session: AsyncSession, goal_type: planning.GoalType, goal: dict[str, Any]) -> str:
    """A name for a suggested goal made of catalog names, for when the model's words are not shown."""
    _, programs, opportunity_id = goal_arguments(goal)
    if goal_type is planning.GoalType.UNIVERSITY:
        found = await catalog.get_programs(session, programs)
        names = list(dict.fromkeys(f"{p.organization_name}, {p.name}" for p in found))
        return "Поступить: " + "; ".join(names)
    internships = await catalog.get_opportunities(session, [opportunity_id] if opportunity_id else [])
    return "Стажировка: " + "; ".join(f"{o.organization_name}, {o.title}" for o in internships)


def _pricer(claimed: _Claimed, scope: SessionScope) -> Any:
    async def price(goal: dict[str, Any]) -> dict[str, Any]:
        try:
            goal_type, programs, opportunity_id = goal_arguments(goal)
            async with scope() as session:
                counted = await price_of_goal(
                    session, claimed.user_id, goal_type=goal_type, program_ids=programs, opportunity_id=opportunity_id
                )
                counted["title"] = await _goal_title(session, goal_type, goal)
        except (ToolInputError, AppError):
            # Not in the catalog, over the limit of variants, not for this person: such a goal is not offered.
            return {"feasible": False}
        return counted

    return price


async def execute_run(run_id: uuid.UUID, model: ChatModel | None, *, scope: SessionScope) -> str:
    """Walks a queued run through its graph. Returns the final status; a run that is not queued is left alone."""
    claimed = await _claim(run_id, model, scope)
    if claimed is None:
        return "skipped"
    if model is None:
        return await _fail(claimed, scope, FailureCode.MODEL_UNAVAILABLE, "the model is not configured")
    limits = limits_from(get_settings())
    min_reactions = 0
    if claimed.trigger is RunTrigger.SUGGEST_GOALS:
        async with scope() as session:
            min_reactions = await reactions.threshold(session, claimed.user_id)
    rt = Runtime(
        run_id=claimed.run_id,
        user_id=claimed.user_id,
        trigger=claimed.trigger,
        goal_id=claimed.goal_id,
        model=model,
        limits=limits,
        recorder=Recorder(claimed.run_id, scope),
        scope=scope,
        inputs={**claimed.inputs, "min_reactions": min_reactions},
    )
    rt.messages.append({"role": "system", "content": SYSTEM_PROMPT})
    # What the person wrote themselves may be repeated back to them.
    rt.ledger.add_text(str(claimed.inputs.get("message") or ""))
    try:
        async with asyncio.timeout(limits.max_seconds):
            await graph_for(rt, _pricer(claimed, scope)).ainvoke({"repairs": 0})
        await _store(rt)
    except TimeoutError:
        technical = f"seconds: the run took longer than {limits.max_seconds:g}"
        logger.warning("Agent run %s ended: %s (%s)", run_id, FailureCode.LIMIT_EXCEEDED.value, technical)
        return await _fail(claimed, scope, FailureCode.LIMIT_EXCEEDED, technical, rt)
    except RunFailedError as failure:
        # The reason goes to the log as well as to the run: without it a refusal cannot be told from a breakage.
        logger.warning(
            "Agent run %s ended: %s (%s) at stage %s after %d model calls",
            run_id, failure.code.value, failure.technical or "no details", rt.stage.value, rt.budget.model_calls,
        )  # fmt: skip
        return await _fail(claimed, scope, failure.code, failure.technical, rt, advice=failure.advice)
    except Exception as error:
        # Whatever went wrong, the run ends with a status and the person with an honest line.
        logger.exception("Agent run %s failed at stage %s", run_id, rt.stage.value)
        return await _fail(claimed, scope, FailureCode.INTERNAL, f"{error.__class__.__name__}: {error}", rt)
    return RunStatus.SUCCEEDED.value


async def _store(rt: Runtime) -> None:
    """Writes everything the run gives out in one transaction, together with the mark that it succeeded.

    A route is stored through planning, which checks it by code once more: a plan that
    does not pass is never stored, whatever happened before.
    """
    result: dict[str, Any] = {"message": rt.outcome.message}
    try:
        async with rt.scope() as session:
            proposals: list[uuid.UUID] = []
            if rt.trigger is RunTrigger.BUILD:
                await planning.supersede_proposals(session, rt.user_id)
            for proposal in rt.pending:
                words = rt.outcome.route_texts.get(proposal.strategy.value, {})
                version = await planning.propose_version(
                    session,
                    rt.user_id,
                    strategy=proposal.strategy,
                    candidate_opportunity_ids=proposal.candidate_ids,
                    exclude_opportunity_ids=proposal.exclude_ids,
                    hours_per_week=proposal.hours_per_week,
                    summary=words.get("summary"),
                    risk=words.get("risk"),
                    agent_run_id=rt.run_id,
                )
                if frozenset(str(s.opportunity_id or s.title) for s in version.steps) != proposal.signature:
                    # The catalog or the profile moved on: this is not the route that was checked and explained.
                    raise RunFailedError(FailureCode.PLAN_INVALID, "the route changed while the run was going")
                proposals.append(version.id)
            if rt.trigger is RunTrigger.REPLAN and rt.replan_version_id is not None:
                described = await planning.describe_version(
                    session, rt.replan_version_id, summary=rt.outcome.replan_summary, agent_run_id=rt.run_id
                )
                if described.status is planning.PlanVersionStatus.PROPOSED:
                    proposals.append(described.id)
            for news in rt.events:
                await accompaniment.record_event(
                    session,
                    type=news.type,
                    origin=accompaniment.EventOrigin.USER,
                    user_id=rt.user_id,
                    payload=news.payload,
                )
            result["proposal_version_ids"] = [str(p) for p in proposals]
            result["recorded_events"] = [news.type for news in rt.events]
            if rt.trigger is RunTrigger.SUGGEST_GOALS:
                result["suggested_goals"] = [
                    {"id": f"{rt.run_id}:{number}", **goal} for number, goal in enumerate(rt.outcome.suggestions, 1)
                ]
            elif rt.outcome.message:
                session.add(
                    ChatMessageModel(
                        user_id=rt.user_id,
                        goal_id=rt.goal_id,
                        role=ChatRole.ASSISTANT,
                        content=rt.outcome.message,
                        run_id=rt.run_id,
                    )
                )
            session.add(
                AgentRunStepModel(run_id=rt.run_id, seq=rt.recorder.next_seq(), stage=STEP_RESULT, output=result)
            )
            closed = await repository.finish_run(
                session,
                rt.run_id,
                status=RunStatus.SUCCEEDED,
                now=clock.now(),
                tokens_in=rt.budget.tokens_in,
                tokens_out=rt.budget.tokens_out,
            )
            if not closed:
                # The run was closed as lost while it was still working: nothing of it is stored.
                raise RunFailedError(FailureCode.WORKER_LOST)
    except planning.PlanInvalidError as invalid:
        raise RunFailedError(FailureCode.PLAN_INVALID, str(invalid)) from invalid


async def _fail(
    claimed: _Claimed,
    scope: SessionScope,
    code: FailureCode,
    technical: str | None,
    rt: Runtime | None = None,
    *,
    advice: str = "",
) -> str:
    """Closes a run without a result. In the dialog the person gets the honest line as the answer."""
    status = RunStatus.LIMIT_EXCEEDED if code is FailureCode.LIMIT_EXCEEDED else RunStatus.FAILED
    text = failure_text(code, claimed.trigger) + (f". {advice}" if advice else "")
    async with scope() as session:
        closed = await repository.finish_run(
            session,
            claimed.run_id,
            status=status,
            now=clock.now(),
            error=code.value,
            tokens_in=rt.budget.tokens_in if rt else None,
            tokens_out=rt.budget.tokens_out if rt else None,
        )
        if not closed:
            return "skipped"
        steps = await repository.list_steps(session, claimed.run_id)
        session.add(
            AgentRunStepModel(
                run_id=claimed.run_id,
                seq=max((s.seq for s in steps), default=0) + 1,
                stage=STEP_RESULT,
                output={"message": text},
                error=technical,
            )
        )
        if claimed.trigger is RunTrigger.CHAT:
            session.add(
                ChatMessageModel(
                    user_id=claimed.user_id,
                    goal_id=claimed.goal_id,
                    role=ChatRole.ASSISTANT,
                    content=text,
                    run_id=claimed.run_id,
                )
            )
    return status.value


async def fail_stale_runs(scope: SessionScope) -> int:
    """Closes runs that have been open longer than a run may last: their worker is gone or never came."""
    limit = get_settings().agent_max_seconds + STALE_GRACE_SECONDS
    async with scope() as session:
        stale = await repository.stale_run_ids(session, timedelta(seconds=limit))
        runs = [run for run_id in stale if (run := await repository.get_run(session, run_id)) is not None]
        lost = [_Claimed(r.id, r.user_id, r.goal_id, RunTrigger(r.trigger), {}) for r in runs]
    closed = [await _fail(run, scope, FailureCode.WORKER_LOST, "no worker finished the run in time") for run in lost]
    return sum(1 for status in closed if status != "skipped")


# --- reading ------------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class RunView:
    """A run as the dialog panel shows it."""

    id: uuid.UUID
    user_id: uuid.UUID
    goal_id: uuid.UUID | None
    trigger: RunTrigger
    status: RunStatus
    current_stage: Stage | None
    """The stage in progress; ``None`` before the start and after the end."""
    completed_stages: tuple[Stage, ...]
    message: str | None
    """The run's words for the person: the explanation, or the honest line when there is no result."""
    proposal_version_ids: tuple[uuid.UUID, ...]
    """Versions of the plan the run proposed. They wait for the person's decision."""
    error: str | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    result: dict[str, Any] | None = None


async def view_runs(session: AsyncSession, runs: list[AgentRunModel]) -> list[RunView]:
    rows: dict[uuid.UUID, list[AgentRunStepModel]] = {run.id: [] for run in runs}
    for row in await repository.list_stage_rows(session, [run.id for run in runs]):
        rows[row.run_id].append(row)
    views: list[RunView] = []
    for run in runs:
        stages = [row for row in rows[run.id] if row.stage in _STAGES]
        result = next((row.output for row in rows[run.id] if row.stage == STEP_RESULT), None) or {}
        running = run.status == RunStatus.RUNNING
        current = Stage(stages[-1].stage) if running and stages and stages[-1].output is None else None
        done = dict.fromkeys(Stage(row.stage) for row in stages if row.output is not None)
        views.append(
            RunView(
                id=run.id,
                user_id=run.user_id,
                goal_id=run.goal_id,
                trigger=RunTrigger(run.trigger),
                status=RunStatus(run.status),
                current_stage=current,
                # A stage that is being redone (the repair of a route) is in progress, not passed.
                completed_stages=tuple(stage for stage in done if stage is not current),
                message=result.get("message"),
                proposal_version_ids=tuple(uuid.UUID(v) for v in result.get("proposal_version_ids") or []),
                error=run.error,
                created_at=run.created_at,
                started_at=run.started_at,
                finished_at=run.finished_at,
                result=result or None,
            )
        )
    return views


async def view_run(session: AsyncSession, run: AgentRunModel) -> RunView:
    return (await view_runs(session, [run]))[0]
