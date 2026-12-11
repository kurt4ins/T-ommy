"""HTTP endpoints of the agent: runs with their stages, the dialog panel and suggested goals."""

import uuid
from datetime import date, datetime
from typing import Annotated

import msgspec
from litestar import Controller, get, post
from litestar.params import Body, FromPath, FromQuery
from litestar.status_codes import HTTP_200_OK, HTTP_201_CREATED
from sqlalchemy.ext.asyncio import AsyncSession

from tnavigator.modules.accounts.interface import AuthRequest
from tnavigator.modules.agent.application import chat, interview, route_plan, runs, suggestions
from tnavigator.modules.agent.domain.errors import RunNotFoundError, TriggerNotAllowedError
from tnavigator.modules.agent.domain.values import ChatRole, RunStatus, RunTrigger, Stage
from tnavigator.modules.agent.infrastructure import repository
from tnavigator.modules.planning import interface as planning
from tnavigator.web import DbSession


class RunResponse(msgspec.Struct):
    id: uuid.UUID
    trigger: RunTrigger
    status: RunStatus
    current_stage: Stage | None
    """The stage in progress; null before the start and after the end."""
    completed_stages: list[Stage]
    message: str | None
    """The explanation for the person, or the honest line when the run gave no result."""
    proposal_version_ids: list[uuid.UUID]
    """Versions of the plan the run proposed. The person accepts or rejects them through planning."""
    error: str | None
    """A short code of the reason when there is no result: model_unavailable, limit_exceeded, plan_invalid..."""
    created_at: datetime
    finished_at: datetime | None


class StartRunRequest(msgspec.Struct):
    trigger: RunTrigger
    """``build`` for routes to the active goal, ``suggest_goals`` for goals from reactions in the feed."""


class ChatMessageResponse(msgspec.Struct):
    id: uuid.UUID
    role: ChatRole
    content: str
    run_id: uuid.UUID | None
    created_at: datetime
    proposal_version_id: uuid.UUID | None
    """Set when the answer comes with a version of the plan to confirm."""


class ChatStateResponse(msgspec.Struct):
    messages: list[ChatMessageResponse]
    active_run: RunResponse | None
    """The person's run in progress, with its stages."""


class SendMessageRequest(msgspec.Struct):
    content: str


class SuggestedGoalResponse(msgspec.Struct):
    id: str
    type: planning.GoalType
    title: str
    why: str | None
    """Why the goal suits the person. Null when the model's words did not pass the check of facts."""
    duration: str
    """The length of the way in words."""
    hours_per_week: float
    """The busiest week of the route the planner built for this goal."""
    total_hours: int
    steps_with_unknown_hours: int
    """Steps whose hours the catalog does not know: the numbers above do not include them."""
    key_steps: list[str]
    program_ids: list[uuid.UUID]
    opportunity_id: uuid.UUID | None


class SuggestionsResponse(msgspec.Struct):
    suggested_goals: list[SuggestedGoalResponse]
    """Empty until a run that suggests goals has succeeded."""
    reactions_needed: int
    run: RunResponse | None
    """The latest run that suggests goals, whatever its state."""


class RoutePlanStepResponse(msgspec.Struct):
    step_id: uuid.UUID
    title: str
    kind: str
    status: planning.StepStatus
    week_start: date
    week_end: date
    deadline_on: date | None
    hours_planned: int
    how: str | None
    """How to go through the step, in the model's words. Null for a closed step or when the words failed the check."""


class RoutePlanResponse(msgspec.Struct):
    plan_version_id: uuid.UUID
    by_model: bool
    """False when the model is not configured or did not answer: the words are written by code."""
    summary: str
    this_week: list[str]
    steps: list[RoutePlanStepResponse]
    """All steps of the accepted version in the order to go through them."""


class InterviewTurnBody(msgspec.Struct):
    question: str
    answer: str


class InterviewQuestionRequest(msgspec.Struct):
    kind: str
    focus: str
    strengths: list[str] = []
    history: list[InterviewTurnBody] = []


class InterviewQuestionResponse(msgspec.Struct):
    done: bool
    question: str | None


class InterviewRoadmapStepResponse(msgspec.Struct):
    title: str
    description: str


class InterviewRoadmapResponse(msgspec.Struct):
    id: str
    title: str
    summary: str
    workload: str
    tradeoff: str
    steps: list[InterviewRoadmapStepResponse]


class InterviewProgramResponse(msgspec.Struct):
    id: str
    organization: str
    name: str
    code: str | None
    url: str | None


class InterviewOpportunityResponse(msgspec.Struct):
    id: str
    organization: str
    title: str
    kind: str
    url: str | None
    format: str | None


class InterviewCompleteResponse(msgspec.Struct):
    strengths_summary: str
    next_steps: list[str]
    roadmaps: list[InterviewRoadmapResponse]
    universities: list[InterviewProgramResponse]
    internships: list[InterviewOpportunityResponse]


def _run(view: runs.RunView) -> RunResponse:
    return RunResponse(
        id=view.id,
        trigger=view.trigger,
        status=view.status,
        current_stage=view.current_stage,
        completed_stages=list(view.completed_stages),
        message=view.message,
        proposal_version_ids=list(view.proposal_version_ids),
        error=view.error,
        created_at=view.created_at,
        finished_at=view.finished_at,
    )


async def _own_run(session: AsyncSession, user_id: uuid.UUID, run_id: uuid.UUID) -> RunResponse:
    row = await repository.get_run(session, run_id)
    if row is None or row.user_id != user_id:
        raise RunNotFoundError
    return _run(await runs.view_run(session, row))


async def _chat(session: AsyncSession, user_id: uuid.UUID) -> ChatStateResponse:
    state = await chat.chat_state(session, user_id)
    return ChatStateResponse(
        messages=[
            ChatMessageResponse(
                id=m.id,
                role=m.role,
                content=m.content,
                run_id=m.run_id,
                created_at=m.created_at,
                proposal_version_id=m.proposal_version_id,
            )
            for m in state.messages
        ],
        active_run=_run(state.active_run) if state.active_run else None,
    )


class AgentController(Controller):
    path = "/api/agent"
    tags = ("agent",)

    @post("/runs", status_code=HTTP_201_CREATED, summary="Start a run: build routes or suggest goals")
    async def start(
        self, request: AuthRequest, db_session: DbSession, data: Annotated[StartRunRequest, Body()]
    ) -> RunResponse:
        if data.trigger is RunTrigger.BUILD:
            run = await runs.start_run(db_session, user_id=request.user.id, trigger=RunTrigger.BUILD)
            return await _own_run(db_session, request.user.id, run.id)
        if data.trigger is RunTrigger.SUGGEST_GOALS:
            run_id = await suggestions.start_suggesting(db_session, request.user.id)
            return await _own_run(db_session, request.user.id, run_id)
        # A chat run answers a message, a rebuild follows an event: neither is started bare.
        raise TriggerNotAllowedError

    @get("/runs/latest", summary="The latest run of a kind, or null")
    async def latest(
        self, request: AuthRequest, db_session: DbSession, trigger: FromQuery[RunTrigger]
    ) -> RunResponse | None:
        row = await repository.latest_run(db_session, request.user.id, trigger)
        return _run(await runs.view_run(db_session, row)) if row else None

    @get("/runs/{run_id:uuid}", summary="A run: its state, the stage in progress and the stages passed")
    async def read(self, request: AuthRequest, db_session: DbSession, run_id: FromPath[uuid.UUID]) -> RunResponse:
        return await _own_run(db_session, request.user.id, run_id)

    @get("/chat", summary="The dialog panel: messages and the run in progress")
    async def read_chat(self, request: AuthRequest, db_session: DbSession) -> ChatStateResponse:
        return await _chat(db_session, request.user.id)

    @post("/chat", status_code=HTTP_201_CREATED, summary="Send a message. The answer comes with a run")
    async def send(
        self, request: AuthRequest, db_session: DbSession, data: Annotated[SendMessageRequest, Body()]
    ) -> ChatStateResponse:
        await chat.send_message(db_session, request.user.id, data.content)
        return await _chat(db_session, request.user.id)

    @get("/goal-suggestions", summary="Goals suggested from reactions in the feed")
    async def read_suggestions(self, request: AuthRequest, db_session: DbSession) -> SuggestionsResponse:
        found = await suggestions.suggestions(db_session, request.user.id)
        return SuggestionsResponse(
            suggested_goals=[msgspec.convert(goal, SuggestedGoalResponse) for goal in found.goals],
            reactions_needed=found.reactions_needed,
            run=_run(found.run) if found.run else None,
        )

    @post(
        "/exploration",
        status_code=HTTP_201_CREATED,
        summary="No goal chosen: create an exploration goal and build a route of easy steps",
    )
    async def explore(self, request: AuthRequest, db_session: DbSession) -> RunResponse:
        run_id = await suggestions.start_exploration(db_session, request.user.id)
        return await _own_run(db_session, request.user.id, run_id)

    @post("/route-plan", status_code=HTTP_200_OK, summary="The accepted route as a plan of action, told by the model")
    async def describe_route(self, request: AuthRequest, db_session: DbSession) -> RoutePlanResponse:
        found = await route_plan.describe_route(db_session, request.user.id)
        return RoutePlanResponse(
            plan_version_id=found.plan_version_id,
            by_model=found.by_model,
            summary=found.summary,
            this_week=list(found.this_week),
            steps=[
                RoutePlanStepResponse(
                    step_id=s.step_id,
                    title=s.title,
                    kind=s.kind,
                    status=planning.StepStatus(s.status),
                    week_start=s.week_start,
                    week_end=s.week_end,
                    deadline_on=s.deadline_on,
                    hours_planned=s.hours_planned,
                    how=s.how,
                )
                for s in found.steps
            ],
        )

    @post("/interview/question", summary="Generate next live AI interview question")
    async def interview_question(
        self, request: AuthRequest, db_session: DbSession, data: Annotated[InterviewQuestionRequest, Body()]
    ) -> InterviewQuestionResponse:
        turns = [interview.InterviewTurn(question=t.question, answer=t.answer) for t in data.history]
        result = await interview.next_question(
            db_session,
            request.user.id,
            kind=data.kind,
            focus=data.focus,
            strengths=data.strengths,
            history=turns,
        )
        return InterviewQuestionResponse(done=result.done, question=result.question)

    @post("/interview/complete", summary="Analyze AI interview and return comparison roadmaps + catalog items")
    async def interview_complete(
        self, request: AuthRequest, db_session: DbSession, data: Annotated[InterviewQuestionRequest, Body()]
    ) -> InterviewCompleteResponse:
        turns = [interview.InterviewTurn(question=t.question, answer=t.answer) for t in data.history]
        result = await interview.complete_interview(
            db_session,
            request.user.id,
            kind=data.kind,
            focus=data.focus,
            strengths=data.strengths,
            history=turns,
        )
        return msgspec.convert(result, InterviewCompleteResponse, from_attributes=True)
