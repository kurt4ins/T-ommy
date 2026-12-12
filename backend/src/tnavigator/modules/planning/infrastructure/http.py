"""HTTP endpoints of the planning module: the goal, admission numbers, plan versions and steps."""

import uuid
from datetime import date, datetime
from typing import Annotated, Any

import msgspec
from litestar import Controller, delete, get, post, put
from litestar.params import Body, FromPath, FromQuery
from litestar.status_codes import HTTP_200_OK, HTTP_201_CREATED
from sqlalchemy.ext.asyncio import AsyncSession

from tnavigator.modules.accounts.interface import AuthRequest
from tnavigator.modules.catalog import interface as catalog
from tnavigator.modules.planning import interface as planning
from tnavigator.modules.planning.application import actions
from tnavigator.modules.planning.application import admission as admission_scenarios
from tnavigator.modules.planning.domain.errors import GoalNotFoundError, PlanVersionNotFoundError, StepNotFoundError
from tnavigator.modules.planning.domain.validation import PlanError, PlanErrorCode
from tnavigator.modules.planning.domain.values import (
    EdgeReason,
    Feasibility,
    GoalStatus,
    GoalType,
    PlanVersionStatus,
    SkipReason,
    StepFeedback,
    StepStatus,
    Strategy,
)
from tnavigator.web import DbSession

# --- goal ---------------------------------------------------------------------------------------------


class VariantResponse(msgspec.Struct):
    id: uuid.UUID
    program_id: uuid.UUID | None
    opportunity_id: uuid.UUID | None
    funding: catalog.Funding | None
    priority: int
    """Order of preference, starting from 1."""
    label: str
    """Short name for chips: "ИТМО · Программная инженерия"."""


class GoalResponse(msgspec.Struct):
    id: uuid.UUID
    type: GoalType
    title: str
    status: GoalStatus
    target_date: date | None
    variants: list[VariantResponse]


class FitResponse(msgspec.Struct):
    opportunity_id: uuid.UUID
    problems: list[str]
    """What in the profile keeps the person from this opportunity as a goal. Empty when it fits."""


class CreateGoalRequest(msgspec.Struct):
    type: GoalType
    title: str
    program_ids: list[uuid.UUID] = []
    """For a university goal: programs in the order of preference, up to 4 universities with 4 programs each."""
    opportunity_id: uuid.UUID | None = None
    """For an internship goal: the internship."""
    opportunity_ids: list[uuid.UUID] = []
    """For an internship goal with several internships, in the order of preference."""
    funding: catalog.Funding = catalog.Funding.BUDGET
    target_date: date | None = None


class AddVariantRequest(msgspec.Struct):
    program_id: uuid.UUID | None = None
    opportunity_id: uuid.UUID | None = None
    funding: catalog.Funding | None = None


class ReorderVariantsRequest(msgspec.Struct):
    variant_ids: list[uuid.UUID]
    """Every variant of the goal exactly once, the most wanted first."""


class CloseGoalRequest(msgspec.Struct):
    status: GoalStatus = GoalStatus.ARCHIVED
    """``achieved`` or ``archived``."""


# --- admission ----------------------------------------------------------------------------------------


class VariantAdmissionResponse(msgspec.Struct):
    variant_id: uuid.UUID
    program_id: uuid.UUID
    label: str
    funding: str | None
    result: planning.AdmissionResult
    """The total, the scale, the year of the rules and the gap to last year's passing score for each kind of place."""


class AdmissionResponse(msgspec.Struct):
    variants: list[VariantAdmissionResponse]


class WhatIfRequest(msgspec.Struct):
    subject: str
    delta: int
    """Shift of the score in steps of 5, for example -15."""
    exam_kind: catalog.ExamKind = catalog.ExamKind.EGE


class WhatIfVariantResponse(msgspec.Struct):
    variant_id: uuid.UUID
    program_id: uuid.UUID
    label: str
    before: planning.AdmissionResult
    after: planning.AdmissionResult


class WhatIfResponse(msgspec.Struct):
    subject: str
    exam_kind: catalog.ExamKind
    delta: int
    score_before: int
    score_after: int
    variants: list[WhatIfVariantResponse]


# --- plan ---------------------------------------------------------------------------------------------


class StepResponse(msgspec.Struct):
    id: uuid.UUID
    opportunity_id: uuid.UUID | None
    kind: str
    title: str
    status: StepStatus
    week_start: date
    week_end: date
    deadline_on: date | None
    hours_planned: int
    priority: int
    serves_variant_ids: list[uuid.UUID]
    """More than one variant makes the step a shared node."""
    result: str | None
    """``participant``, ``prize_winner`` or ``winner``, when the person entered a result."""
    result_score: int | None
    result_comment: str | None
    actual_hours: int | None
    feedback: StepFeedback | None
    completed_at: datetime | None


class EdgeResponse(msgspec.Struct):
    from_step_id: uuid.UUID
    to_step_id: uuid.UUID
    reason: EdgeReason


class VersionResponse(msgspec.Struct):
    id: uuid.UUID
    goal_id: uuid.UUID
    number: int
    strategy: Strategy
    status: PlanVersionStatus
    feasibility: Feasibility
    """``conditional``: the version relies on facts not confirmed for this year, see ``metrics.unconfirmed_facts``."""
    summary: str | None
    metrics: dict[str, Any] | None
    steps: list[StepResponse]
    edges: list[EdgeResponse]
    diff: dict[str, Any] | None
    """What changed against the accepted version (``changed``) and what stays (``kept``)."""
    based_on_number: int | None
    """Number of the accepted version the proposal was built on. Send it back when accepting."""
    created_at: datetime | None


class PlanResponse(msgspec.Struct):
    accepted: VersionResponse | None
    proposed: list[VersionResponse]
    """Versions that wait for a decision: strategies to compare or a rebuild after an event."""


class PlanErrorResponse(msgspec.Struct):
    code: PlanErrorCode
    message: str
    step_key: uuid.UUID | None
    """The step id; for a step that is not stored yet, the id of its opportunity."""
    details: dict[str, Any]


class SkippedStrategyResponse(msgspec.Struct):
    strategy: Strategy
    reason: SkipReason
    errors: list[PlanErrorResponse]
    message: str
    """Why the route is not shown, in words for the person."""


class ProposeRequest(msgspec.Struct):
    strategies: list[Strategy] | None = None
    """Default: exams, olympiads and combined for a university goal."""
    hours_per_week: int | None = None
    """Plan with this many hours instead of the profile's ("add hours")."""
    exclude_opportunity_ids: list[uuid.UUID] = []
    opportunity_ids: list[uuid.UUID] | None = None
    """Opportunities to choose from. Default: everything published in the catalog."""


class ProposeResponse(msgspec.Struct):
    versions: list[VersionResponse]
    skipped: list[SkippedStrategyResponse]
    """Strategies that gave no plan to show: empty, the same as another one, or not passing the check."""


class DraftStepResponse(msgspec.Struct):
    step_id: uuid.UUID | None
    opportunity_id: uuid.UUID | None
    kind: str
    title: str
    status: StepStatus
    week_start: date
    week_end: date
    deadline_on: date | None
    hours_planned: int
    priority: int
    serves_variant_ids: list[uuid.UUID]


class DraftRequest(msgspec.Struct):
    strategy: Strategy
    hours_per_week: int | None = None
    exclude_opportunity_ids: list[uuid.UUID] = []
    opportunity_ids: list[uuid.UUID] | None = None


class DraftResponse(msgspec.Struct):
    strategy: Strategy
    steps: list[DraftStepResponse]
    errors: list[PlanErrorResponse]
    metrics: dict[str, Any]


class AcceptRequest(msgspec.Struct):
    based_on_number: int | None = None
    """Number of the accepted version the person was looking at; null when there was none."""


class StepStatusRequest(msgspec.Struct):
    status: StepStatus
    result: str | None = None
    """``participant``, ``prize_winner`` or ``winner``."""
    score: int | None = None
    comment: str | None = None
    actual_hours: int | None = None
    feedback: StepFeedback | None = None


# --- building responses ---------------------------------------------------------------------------------


async def _labels(session: AsyncSession, variants: list[Any]) -> dict[uuid.UUID, str]:
    """Variant id to "university · program", taken from the catalog."""
    program_ids = [v.program_id for v in variants if v.program_id is not None]
    opportunity_ids = [v.opportunity_id for v in variants if v.opportunity_id is not None]
    programs = {p.id: p for p in (await catalog.get_programs(session, program_ids) if program_ids else [])}
    found = await catalog.get_opportunities(session, opportunity_ids) if opportunity_ids else []
    opportunities = {o.id: o for o in found}
    labels: dict[uuid.UUID, str] = {}
    for variant in variants:
        program = programs.get(variant.program_id)
        opportunity = opportunities.get(variant.opportunity_id)
        if program is not None:
            labels[variant.id] = f"{program.organization_name} · {program.name}"
        elif opportunity is not None:
            labels[variant.id] = f"{opportunity.organization_name} · {opportunity.title}"
    return labels


async def _goal_response(session: AsyncSession, goal: planning.Goal) -> GoalResponse:
    labels = await _labels(session, list(goal.variants))
    return GoalResponse(
        id=goal.id,
        type=goal.type,
        title=goal.title,
        status=goal.status,
        target_date=goal.target_date,
        variants=[
            VariantResponse(v.id, v.program_id, v.opportunity_id, v.funding, v.priority, labels.get(v.id, ""))
            for v in goal.variants
        ],
    )


def _step_response(step: planning.PlanStep) -> StepResponse:
    result = step.result or {}
    return StepResponse(
        id=step.id,
        opportunity_id=step.opportunity_id,
        kind=step.kind,
        title=step.title,
        status=step.status,
        week_start=step.week_start,
        week_end=step.week_end,
        deadline_on=step.deadline_on,
        hours_planned=step.hours_planned,
        priority=step.priority,
        serves_variant_ids=list(step.serves_variant_ids),
        result=result.get("result"),
        result_score=result.get("score"),
        result_comment=result.get("comment"),
        actual_hours=step.actual_hours,
        feedback=step.feedback,
        completed_at=step.completed_at,
    )


def _version_response(version: planning.PlanVersion) -> VersionResponse:
    return VersionResponse(
        id=version.id,
        goal_id=version.goal_id,
        number=version.number,
        strategy=version.strategy,
        status=version.status,
        feasibility=version.feasibility,
        summary=version.summary,
        metrics=version.metrics,
        steps=[_step_response(s) for s in version.steps],
        edges=[EdgeResponse(e.from_step_id, e.to_step_id, e.reason) for e in version.edges],
        diff=version.diff,
        based_on_number=version.based_on_number,
        created_at=version.created_at,
    )


def _errors(errors: tuple[PlanError, ...]) -> list[PlanErrorResponse]:
    return [PlanErrorResponse(e.code, e.message, e.step_key, dict(e.details)) for e in errors]


async def _own_version(session: AsyncSession, user_id: uuid.UUID, version_id: uuid.UUID) -> planning.PlanVersion:
    version = await planning.get_version(session, version_id)
    if version is None or await planning.get_plan_owner(session, version.plan_id) != user_id:
        raise PlanVersionNotFoundError
    return version


async def _active_goal_response(session: AsyncSession, user_id: uuid.UUID) -> GoalResponse:
    goal = await planning.get_active_goal(session, user_id)
    if goal is None:
        raise GoalNotFoundError
    return await _goal_response(session, goal)


async def _own_step_response(session: AsyncSession, user_id: uuid.UUID, step_id: uuid.UUID) -> StepResponse:
    step = await planning.get_step(session, step_id)
    if step is None or await planning.get_plan_owner(session, step.plan_id) != user_id:
        raise StepNotFoundError
    return _step_response(step)


class PlanningController(Controller):
    path = "/api/planning"
    tags = ("planning",)

    # --- goal ---

    @get("/goal", summary="The active goal with its variants")
    async def read_goal(self, request: AuthRequest, db_session: DbSession) -> GoalResponse:
        return await _active_goal_response(db_session, request.user.id)

    @post("/goal", status_code=HTTP_201_CREATED, summary="Create the goal")
    async def create_goal(
        self, data: Annotated[CreateGoalRequest, Body()], request: AuthRequest, db_session: DbSession
    ) -> GoalResponse:
        opportunity_ids = [*([data.opportunity_id] if data.opportunity_id else []), *data.opportunity_ids]
        variants = [
            *(planning.NewVariant(program_id=i, funding=data.funding) for i in data.program_ids),
            *(planning.NewVariant(opportunity_id=i) for i in dict.fromkeys(opportunity_ids)),
        ]
        goal = await planning.create_goal(
            db_session,
            request.user.id,
            type=data.type,
            title=data.title,
            target_date=data.target_date,
            variants=variants,
        )
        return await _goal_response(db_session, goal)

    @get("/fit", summary="What in the profile keeps the person from these opportunities as goals")
    async def read_fit(
        self, opportunity_ids: FromQuery[list[uuid.UUID]], request: AuthRequest, db_session: DbSession
    ) -> list[FitResponse]:
        found = await planning.fit(db_session, request.user.id, opportunity_ids)
        return [FitResponse(i, found[i]) for i in dict.fromkeys(opportunity_ids) if i in found]

    @post("/goal/close", status_code=HTTP_200_OK, summary="Mark the goal achieved or put it aside")
    async def close_goal(
        self, data: Annotated[CloseGoalRequest, Body()], request: AuthRequest, db_session: DbSession
    ) -> GoalResponse:
        return await _goal_response(db_session, await planning.close_goal(db_session, request.user.id, data.status))

    @post("/goal/variants", status_code=HTTP_201_CREATED, summary="Add a variant to the goal")
    async def add_variant(
        self, data: Annotated[AddVariantRequest, Body()], request: AuthRequest, db_session: DbSession
    ) -> GoalResponse:
        await actions.add_variant(
            db_session, request.user.id, planning.NewVariant(data.program_id, data.opportunity_id, data.funding)
        )
        return await _active_goal_response(db_session, request.user.id)

    @delete("/goal/variants/{variant_id:uuid}", status_code=HTTP_200_OK, summary="Remove a variant from the goal")
    async def remove_variant(
        self, variant_id: FromPath[uuid.UUID], request: AuthRequest, db_session: DbSession
    ) -> GoalResponse:
        await actions.remove_variant(db_session, request.user.id, variant_id)
        return await _active_goal_response(db_session, request.user.id)

    @put("/goal/variants/order", summary="Set the order of preference of the variants")
    async def reorder_variants(
        self, data: Annotated[ReorderVariantsRequest, Body()], request: AuthRequest, db_session: DbSession
    ) -> GoalResponse:
        goal = await planning.reorder_variants(db_session, request.user.id, data.variant_ids)
        return await _goal_response(db_session, goal)

    # --- admission ---

    @get("/admission", summary="The person's total, last year's passing score and the gap for every program")
    async def read_admission(self, request: AuthRequest, db_session: DbSession) -> AdmissionResponse:
        goal = await planning.get_active_goal(db_session, request.user.id)
        labels = await _labels(db_session, list(goal.variants)) if goal else {}
        return AdmissionResponse(
            [
                VariantAdmissionResponse(a.variant_id, a.program_id, labels.get(a.variant_id, ""), a.funding, a.result)
                for a in await planning.get_admission(db_session, request.user.id)
            ]
        )

    @post("/what-if", status_code=HTTP_200_OK, summary="Shift one subject's score and see the gaps. Stores nothing")
    async def what_if(
        self, data: Annotated[WhatIfRequest, Body()], request: AuthRequest, db_session: DbSession
    ) -> WhatIfResponse:
        scenario, variants = await admission_scenarios.run_what_if(
            db_session, request.user.id, subject=data.subject, delta=data.delta, exam_kind=data.exam_kind
        )
        labels = await _labels(db_session, variants)
        return WhatIfResponse(
            subject=data.subject,
            exam_kind=data.exam_kind,
            delta=scenario.delta,
            score_before=scenario.score_before,
            score_after=scenario.score_after,
            variants=[
                WhatIfVariantResponse(v.id, line.program_id, labels.get(v.id, ""), line.before, line.after)
                for v, line in zip(variants, scenario.lines, strict=True)
            ],
        )

    # --- plan ---

    @get("/plan", summary="The accepted version of the plan and the versions that wait for a decision")
    async def read_plan(self, request: AuthRequest, db_session: DbSession) -> PlanResponse:
        if await planning.get_active_goal(db_session, request.user.id) is None:
            raise GoalNotFoundError
        accepted = await planning.get_accepted_version(db_session, request.user.id)
        proposed = await planning.list_versions(db_session, request.user.id, status=PlanVersionStatus.PROPOSED)
        return PlanResponse(
            accepted=_version_response(accepted) if accepted else None,
            proposed=[_version_response(v) for v in proposed],
        )

    @get("/plan/versions", summary="All versions of the plan, oldest first")
    async def list_versions(
        self, request: AuthRequest, db_session: DbSession, status: FromQuery[PlanVersionStatus | None] = None
    ) -> list[VersionResponse]:
        versions = await planning.list_versions(db_session, request.user.id, status=status)
        return [_version_response(v) for v in versions]

    @post("/plan/versions", status_code=HTTP_201_CREATED, summary="Build and propose routes to compare")
    async def propose(
        self, data: Annotated[ProposeRequest, Body()], request: AuthRequest, db_session: DbSession
    ) -> ProposeResponse:
        proposals = await planning.propose_strategies(
            db_session,
            request.user.id,
            strategies=data.strategies,
            candidate_opportunity_ids=data.opportunity_ids,
            exclude_opportunity_ids=data.exclude_opportunity_ids,
            hours_per_week=data.hours_per_week,
        )
        return ProposeResponse(
            versions=[_version_response(v) for v in proposals.versions],
            skipped=[
                SkippedStrategyResponse(s.strategy, s.reason, _errors(s.errors), s.message) for s in proposals.skipped
            ],
        )

    @post("/plan/draft", status_code=HTTP_200_OK, summary="Build and check a route without storing it")
    async def draft(
        self, data: Annotated[DraftRequest, Body()], request: AuthRequest, db_session: DbSession
    ) -> DraftResponse:
        built = await planning.build_draft(
            db_session,
            request.user.id,
            strategy=data.strategy,
            candidate_opportunity_ids=data.opportunity_ids,
            exclude_opportunity_ids=data.exclude_opportunity_ids,
            hours_per_week=data.hours_per_week,
        )
        return DraftResponse(
            strategy=built.strategy,
            steps=[
                DraftStepResponse(
                    s.step_id,
                    s.opportunity_id,
                    s.kind,
                    s.title,
                    s.status,
                    s.week_start,
                    s.week_end,
                    s.deadline_on,
                    s.hours_planned,
                    s.priority,
                    list(s.serves_variant_ids),
                )
                for s in built.steps
            ],
            errors=_errors(built.errors),
            metrics=built.metrics,
        )

    @get("/plan/versions/{version_id:uuid}", summary="One version of the plan")
    async def read_version(
        self, version_id: FromPath[uuid.UUID], request: AuthRequest, db_session: DbSession
    ) -> VersionResponse:
        return _version_response(await _own_version(db_session, request.user.id, version_id))

    @get("/plan/versions/{version_id:uuid}/validation", summary="Check a version against today's catalog and profile")
    async def validate_version(
        self, version_id: FromPath[uuid.UUID], request: AuthRequest, db_session: DbSession
    ) -> list[PlanErrorResponse]:
        await _own_version(db_session, request.user.id, version_id)
        return _errors(await planning.validate_version(db_session, version_id))

    @post("/plan/versions/{version_id:uuid}/accept", status_code=HTTP_200_OK, summary="Accept a proposed version")
    async def accept_version(
        self,
        version_id: FromPath[uuid.UUID],
        data: Annotated[AcceptRequest, Body()],
        request: AuthRequest,
        db_session: DbSession,
    ) -> VersionResponse:
        version = await planning.accept_version(
            db_session, request.user.id, version_id, based_on_number=data.based_on_number
        )
        return _version_response(version)

    @post("/plan/versions/{version_id:uuid}/reject", status_code=HTTP_200_OK, summary="Reject a proposed version")
    async def reject_version(
        self, version_id: FromPath[uuid.UUID], request: AuthRequest, db_session: DbSession
    ) -> VersionResponse:
        return _version_response(await planning.reject_version(db_session, request.user.id, version_id))

    # --- steps ---

    @get("/steps/{step_id:uuid}", summary="One step with its schedule")
    async def read_step(
        self, step_id: FromPath[uuid.UUID], request: AuthRequest, db_session: DbSession
    ) -> StepResponse:
        return await _own_step_response(db_session, request.user.id, step_id)

    @post("/steps/{step_id:uuid}/status", status_code=HTTP_200_OK, summary="Mark progress, a result or feedback")
    async def mark_step(
        self,
        step_id: FromPath[uuid.UUID],
        data: Annotated[StepStatusRequest, Body()],
        request: AuthRequest,
        db_session: DbSession,
    ) -> StepResponse:
        entered = {"result": data.result, "score": data.score, "comment": data.comment}
        result = {key: value for key, value in entered.items() if value is not None}
        await actions.mark_step(
            db_session,
            request.user.id,
            step_id,
            data.status,
            result=result or None,
            actual_hours=data.actual_hours,
            feedback=data.feedback,
        )
        return await _own_step_response(db_session, request.user.id, step_id)
