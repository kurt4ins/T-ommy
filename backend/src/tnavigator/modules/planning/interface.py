"""Public interface of the planning module.

Other modules import only from this file. Every function takes the caller's
``AsyncSession`` and takes part in the caller's transaction.

Planning is plain deterministic code: no model is called here. The agent uses these
functions as tools: it picks candidate opportunities, asks for a draft, reads the
validator's errors and proposes versions; the person accepts or rejects them.
"""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from tnavigator.modules.catalog.interface import Funding
from tnavigator.modules.planning.domain.admission import (
    AdmissionResult,
    BenefitLine,
    BenefitState,
    FundingComparison,
    Problem,
    Reason,
    SubjectLine,
    VariantAdmission,
    Verdict,
    WhatIf,
    WhatIfLine,
    WhatIfNoScoreError,
    WhatIfStepError,
)
from tnavigator.modules.planning.domain.builder import FactKind, NeedKind, UnconfirmedFact, UncoveredNeed
from tnavigator.modules.planning.domain.errors import (
    GoalExistsError,
    GoalNotFoundError,
    PlanInvalidError,
    PlanVersionNotFoundError,
    PlanVersionNotProposedError,
    PlanVersionStaleError,
    ProfileRequiredError,
    StepAlreadyDoneError,
    StepNotFoundError,
    StepResultInvalidError,
    StepResultLockedError,
    VariantInvalidError,
    VariantLimitError,
    VariantNotFoundError,
)
from tnavigator.modules.planning.domain.goals import NewVariant
from tnavigator.modules.planning.domain.ownprep import stored_opportunity_id
from tnavigator.modules.planning.domain.recommendations import RecommendationCheck, check_recommendation
from tnavigator.modules.planning.domain.validation import PlanError, PlanErrorCode, SkippedStrategy
from tnavigator.modules.planning.domain.values import (
    EdgeReason,
    Feasibility,
    GoalStatus,
    GoalType,
    PlanVersionStatus,
    RecommendationVerdict,
    ReplanResolution,
    SkipReason,
    StepFeedback,
    StepStatus,
    Strategy,
    VariantStatus,
)
from tnavigator.modules.planning.domain.versions import DiffKind, ReplanEvent

__all__ = [
    "AdmissionResult",
    "BenefitLine",
    "BenefitState",
    "DiffKind",
    "DraftStep",
    "EdgeReason",
    "FactKind",
    "Feasibility",
    "FundingComparison",
    "Goal",
    "GoalExistsError",
    "GoalNotFoundError",
    "GoalStatus",
    "GoalType",
    "GoalVariant",
    "NeedKind",
    "NewVariant",
    "PlanDraft",
    "PlanError",
    "PlanErrorCode",
    "PlanInvalidError",
    "PlanStep",
    "PlanVersion",
    "PlanVersionNotFoundError",
    "PlanVersionNotProposedError",
    "PlanVersionStaleError",
    "PlanVersionStatus",
    "Problem",
    "ProfileRequiredError",
    "Proposals",
    "Reason",
    "RecommendationCheck",
    "RecommendationVerdict",
    "ReplanEvent",
    "ReplanOutcome",
    "ReplanResolution",
    "SkipReason",
    "SkippedStrategy",
    "StepAlreadyDoneError",
    "StepEdge",
    "StepFeedback",
    "StepNotFoundError",
    "StepResultInvalidError",
    "StepResultLockedError",
    "StepStatus",
    "Strategy",
    "SubjectLine",
    "UnconfirmedFact",
    "UncoveredNeed",
    "VariantAdmission",
    "VariantInvalidError",
    "VariantLimitError",
    "VariantNotFoundError",
    "VariantStatus",
    "Verdict",
    "WhatIf",
    "WhatIfLine",
    "WhatIfNoScoreError",
    "WhatIfStepError",
    "accept_version",
    "add_variant",
    "build_draft",
    "close_goal",
    "create_goal",
    "describe_version",
    "find_plan_ids_affected_by",
    "get_accepted_version",
    "get_active_goal",
    "get_admission",
    "get_plan_owner",
    "get_step",
    "get_version",
    "list_versions",
    "propose_strategies",
    "propose_version",
    "recommendation_check",
    "reject_version",
    "remove_variant",
    "reorder_variants",
    "replan",
    "set_step_status",
    "supersede_proposals",
    "validate_version",
    "what_if",
]


@dataclass(frozen=True, slots=True)
class GoalVariant:
    """A university program or a specific internship: exactly one of the two ids is set."""

    id: uuid.UUID
    program_id: uuid.UUID | None
    opportunity_id: uuid.UUID | None
    funding: Funding | None
    priority: int
    status: str


@dataclass(frozen=True, slots=True)
class Goal:
    id: uuid.UUID
    user_id: uuid.UUID
    type: GoalType
    title: str
    status: GoalStatus
    target_date: date | None
    variants: tuple[GoalVariant, ...]


@dataclass(frozen=True, slots=True)
class PlanStep:
    """A step together with its schedule in one version of the plan."""

    id: uuid.UUID
    plan_id: uuid.UUID
    opportunity_id: uuid.UUID | None
    kind: str
    title: str
    status: StepStatus
    week_start: date
    week_end: date
    deadline_on: date | None
    hours_planned: int
    priority: int
    serves_variant_ids: tuple[uuid.UUID, ...]
    """Goal variants the step works for. More than one makes it a shared node."""
    result: dict[str, Any] | None = None
    """As the person entered it: ``{"result": "prize_winner", "score": 87, "comment": "..."}``, every key optional."""
    actual_hours: int | None = None
    feedback: StepFeedback | None = None
    completed_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class StepEdge:
    from_step_id: uuid.UUID
    to_step_id: uuid.UUID
    reason: EdgeReason


@dataclass(frozen=True, slots=True)
class PlanVersion:
    id: uuid.UUID
    plan_id: uuid.UUID
    goal_id: uuid.UUID
    number: int
    strategy: Strategy
    status: PlanVersionStatus
    feasibility: Feasibility
    """``conditional`` when the version relies on facts listed in ``metrics["unconfirmed_facts"]``."""
    summary: str | None
    metrics: dict[str, Any] | None
    steps: tuple[PlanStep, ...]
    edges: tuple[StepEdge, ...]
    diff: dict[str, Any] | None = None
    """What the version changes against the accepted one it was built on, and what it keeps."""
    based_on_number: int | None = None
    """Number of the accepted version the proposal was built on. Passed back when accepting."""
    trigger_event_id: uuid.UUID | None = None
    created_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class DraftStep:
    """A step of a plan that is not stored yet. A new step has no id, only its opportunity."""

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
    serves_variant_ids: tuple[uuid.UUID, ...]


@dataclass(frozen=True, slots=True)
class PlanDraft:
    """What the builder made for a strategy and what the check by code says about it. Nothing is stored."""

    strategy: Strategy
    steps: tuple[DraftStep, ...]
    errors: tuple[PlanError, ...]
    """Empty when the plan may be proposed."""
    metrics: dict[str, Any]
    uncovered: tuple[UncoveredNeed, ...]
    """Needs of the goal that no suitable opportunity covers."""
    unconfirmed: tuple[UnconfirmedFact, ...]


@dataclass(frozen=True, slots=True)
class Proposals:
    versions: tuple[PlanVersion, ...]
    skipped: tuple[SkippedStrategy, ...]


@dataclass(frozen=True, slots=True)
class ReplanOutcome:
    resolution: ReplanResolution
    version: PlanVersion | None
    errors: tuple[PlanError, ...]
    """Set when the rebuilt plan did not pass the check: nothing is stored, the accepted version stays."""


# --- reading -----------------------------------------------------------------------------------------


async def _goal(session: AsyncSession, row: Any) -> Goal:
    from tnavigator.modules.planning.infrastructure import repository  # noqa: PLC0415

    variants = await repository.list_variants(session, row.id)
    return Goal(
        id=row.id,
        user_id=row.user_id,
        type=GoalType(row.type),
        title=row.title,
        status=GoalStatus(row.status),
        target_date=row.target_date,
        variants=tuple(_variant(v) for v in variants),
    )


def _variant(row: Any) -> GoalVariant:
    return GoalVariant(
        id=row.id,
        program_id=row.program_id,
        opportunity_id=row.opportunity_id,
        funding=Funding(row.funding) if row.funding else None,
        priority=row.priority,
        status=row.status,
    )


def _step(row: Any, schedule: Any, serves: tuple[uuid.UUID, ...]) -> PlanStep:
    return PlanStep(
        id=row.id,
        plan_id=row.plan_id,
        opportunity_id=row.opportunity_id,
        kind=row.kind,
        title=row.title,
        status=StepStatus(row.status),
        week_start=schedule.week_start,
        week_end=schedule.week_end,
        deadline_on=schedule.deadline_on,
        hours_planned=schedule.hours_planned,
        priority=schedule.priority,
        serves_variant_ids=serves,
        result=row.result,
        actual_hours=row.actual_hours,
        feedback=StepFeedback(row.feedback) if row.feedback else None,
        completed_at=row.completed_at,
    )


async def _version(session: AsyncSession, row: Any) -> PlanVersion:
    from tnavigator.modules.planning.infrastructure import repository  # noqa: PLC0415

    plan = await repository.get_plan(session, row.plan_id)
    steps = {step.id: step for step in await repository.list_steps(session, row.plan_id)}
    schedule = await repository.list_schedule(session, row.id)
    serves: dict[uuid.UUID, list[uuid.UUID]] = {}
    for link in await repository.list_links(session, row.id):
        if link.goal_variant_id not in serves.setdefault(link.step_id, []):
            serves[link.step_id].append(link.goal_variant_id)
    ordered = sorted(schedule, key=lambda s: (s.week_start, s.deadline_on or date.max, steps[s.step_id].title))
    return PlanVersion(
        id=row.id,
        plan_id=row.plan_id,
        goal_id=plan.goal_id if plan else row.plan_id,
        number=row.number,
        strategy=Strategy(row.strategy),
        status=PlanVersionStatus(row.status),
        feasibility=Feasibility(row.feasibility),
        summary=row.summary,
        metrics=row.metrics,
        steps=tuple(_step(steps[s.step_id], s, tuple(serves.get(s.step_id, ()))) for s in ordered),
        edges=tuple(
            StepEdge(e.from_step_id, e.to_step_id, EdgeReason(e.reason))
            for e in await repository.list_edges(session, row.id)
        ),
        diff=row.diff,
        based_on_number=(row.diff or {}).get("base_version"),
        trigger_event_id=row.trigger_event_id,
        created_at=row.created_at,
    )


async def get_active_goal(session: AsyncSession, user_id: uuid.UUID) -> Goal | None:
    """A person has at most one active goal."""
    from tnavigator.modules.planning.infrastructure import repository  # noqa: PLC0415

    row = await repository.get_active_goal(session, user_id)
    return await _goal(session, row) if row else None


async def get_accepted_version(session: AsyncSession, user_id: uuid.UUID) -> PlanVersion | None:
    """The accepted version of the plan of the person's active goal."""
    from tnavigator.modules.planning.infrastructure import repository  # noqa: PLC0415

    goal = await repository.get_active_goal(session, user_id)
    plan = await repository.get_plan_of_goal(session, goal.id) if goal else None
    if plan is None or plan.accepted_version_id is None:
        return None
    return await get_version(session, plan.accepted_version_id)


async def get_version(session: AsyncSession, plan_version_id: uuid.UUID) -> PlanVersion | None:
    from tnavigator.modules.planning.infrastructure import repository  # noqa: PLC0415

    row = await repository.get_version(session, plan_version_id)
    return await _version(session, row) if row else None


async def list_versions(
    session: AsyncSession, user_id: uuid.UUID, *, status: PlanVersionStatus | None = None
) -> list[PlanVersion]:
    """Versions of the plan of the person's active goal, oldest first. ``proposed`` ones wait for a decision."""
    from tnavigator.modules.planning.infrastructure import repository  # noqa: PLC0415

    goal = await repository.get_active_goal(session, user_id)
    plan = await repository.get_plan_of_goal(session, goal.id) if goal else None
    if plan is None:
        return []
    return [await _version(session, row) for row in await repository.list_versions(session, plan.id, status=status)]


async def get_step(session: AsyncSession, step_id: uuid.UUID) -> PlanStep | None:
    """The step with its schedule in the accepted version of its plan.

    A step the accepted version no longer has (finished earlier, or dropped by a rebuild)
    comes with its schedule from the latest version that had it.
    """
    from tnavigator.modules.planning.infrastructure import repository  # noqa: PLC0415

    row = await repository.get_step(session, step_id)
    plan = await repository.get_plan(session, row.plan_id) if row else None
    if row is None or plan is None:
        return None
    schedule = None
    serves: tuple[uuid.UUID, ...] = ()
    if plan.accepted_version_id is not None:
        accepted = {s.step_id: s for s in await repository.list_schedule(session, plan.accepted_version_id)}
        schedule = accepted.get(step_id)
        links = await repository.list_links(session, plan.accepted_version_id)
        serves = tuple(dict.fromkeys(link.goal_variant_id for link in links if link.step_id == step_id))
    if schedule is None:
        schedule = (await repository.latest_schedules(session, plan.id)).get(step_id)
    return _step(row, schedule, serves) if schedule else None


async def get_plan_owner(session: AsyncSession, plan_id: uuid.UUID) -> uuid.UUID | None:
    """The user the plan belongs to."""
    from tnavigator.modules.planning.infrastructure import repository  # noqa: PLC0415

    return await repository.get_plan_owner(session, plan_id)


async def find_plan_ids_affected_by(
    session: AsyncSession,
    *,
    opportunity_ids: Sequence[uuid.UUID] = (),
    program_ids: Sequence[uuid.UUID] = (),
) -> list[uuid.UUID]:
    """Plans of active goals whose accepted version uses any of these opportunities or programs."""
    from tnavigator.modules.planning.infrastructure import repository  # noqa: PLC0415

    return await repository.find_plan_ids_using(
        session, opportunity_ids=list(opportunity_ids), program_ids=list(program_ids)
    )


# --- progress ----------------------------------------------------------------------------------------


async def set_step_status(
    session: AsyncSession,
    step_id: uuid.UUID,
    status: StepStatus,
    *,
    result: dict[str, Any] | None = None,
    actual_hours: int | None = None,
    feedback: StepFeedback | None = None,
) -> bool:
    """Marks progress on a step. Returns ``False`` when neither the status nor the result changed.

    Marking an already finished step again (a second tap on "done" in the bot) changes nothing,
    so the caller records a ``step_result`` event only on ``True``. This function does not
    record the event itself. Feedback and actual hours are saved without counting as a change.

    A step that becomes ``done`` adds its result to the profile (an achievement and the skills
    of its outcomes). A finished step cannot be taken back (``StepAlreadyDoneError``) and
    a recorded result cannot be replaced (``StepResultLockedError``).
    """
    from tnavigator.modules.planning.application import steps  # noqa: PLC0415

    return await steps.set_step_status(
        session, step_id, status, result=result, actual_hours=actual_hours, feedback=feedback
    )


# --- goals -------------------------------------------------------------------------------------------


async def create_goal(
    session: AsyncSession,
    user_id: uuid.UUID,
    *,
    type: GoalType,  # noqa: A002 - mirrors the column name
    title: str,
    target_date: date | None = None,
    variants: Sequence[NewVariant] = (),
) -> Goal:
    """Creates the person's active goal with variants in the order of preference, and its empty plan.

    A university goal takes up to 4 universities with up to 4 programs each, an internship goal
    up to 4 internships, an exploration goal no variants. ``GoalExistsError`` when there is an active goal.
    """
    from tnavigator.modules.planning.application import goals  # noqa: PLC0415

    row = await goals.create_goal(
        session, user_id, goal_type=type, title=title, target_date=target_date, variants=variants
    )
    return await _goal(session, row)


async def add_variant(session: AsyncSession, user_id: uuid.UUID, variant: NewVariant) -> Goal:
    from tnavigator.modules.planning.application import goals  # noqa: PLC0415

    row = await goals.add_variant(session, user_id, variant)
    return await _goal(session, await _goal_row(session, row.goal_id))


async def remove_variant(session: AsyncSession, user_id: uuid.UUID, variant_id: uuid.UUID) -> Goal:
    from tnavigator.modules.planning.application import goals  # noqa: PLC0415

    row = await goals.remove_variant(session, user_id, variant_id)
    return await _goal(session, await _goal_row(session, row.goal_id))


async def reorder_variants(session: AsyncSession, user_id: uuid.UUID, variant_ids: Sequence[uuid.UUID]) -> Goal:
    """Sets the order of preference. The list names every variant of the goal exactly once."""
    from tnavigator.modules.planning.application import goals  # noqa: PLC0415

    rows = await goals.reorder_variants(session, user_id, variant_ids)
    goal = await get_active_goal(session, user_id)
    if goal is None or not all(r.goal_id == goal.id for r in rows):
        raise GoalNotFoundError
    return goal


async def close_goal(session: AsyncSession, user_id: uuid.UUID, status: GoalStatus = GoalStatus.ARCHIVED) -> Goal:
    """Marks the active goal achieved or archived. The plan and everything done stay in the database."""
    from tnavigator.modules.planning.application import goals  # noqa: PLC0415

    return await _goal(session, await goals.close_goal(session, user_id, status))


async def unreachable_goal(session: AsyncSession, user_id: uuid.UUID) -> tuple[str, ...]:
    """Why no variant of the person's active goal can be reached, one line per variant, in words for the person.

    Empty when a route can be tried: at least one variant is within reach, or there is nothing to tell by.
    A line names the target and what stands in the way, for example the region or the hours in the profile.
    """
    from tnavigator.modules.planning.application import goals  # noqa: PLC0415

    return await goals.unreachable_goal(session, user_id)


async def fit(
    session: AsyncSession, user_id: uuid.UUID, opportunity_ids: Sequence[uuid.UUID]
) -> dict[uuid.UUID, list[str]]:
    """For each opportunity, what in the person's profile keeps them from it as a goal, in words for the person.

    An empty list means nothing personal stands in the way. Shown where a goal is chosen, so that
    the person changes the profile or picks another goal before a route is asked for.
    """
    from tnavigator.modules.planning.application import goals  # noqa: PLC0415

    return await goals.fit(session, user_id, opportunity_ids)


async def _goal_row(session: AsyncSession, goal_id: uuid.UUID) -> Any:
    from tnavigator.modules.planning.infrastructure import repository  # noqa: PLC0415

    row = await repository.get_goal(session, goal_id)
    if row is None:
        raise GoalNotFoundError
    return row


# --- building and deciding ----------------------------------------------------------------------------


def _options(
    candidate_opportunity_ids: Sequence[uuid.UUID] | None,
    exclude_opportunity_ids: Sequence[uuid.UUID],
    hours_per_week: int | None,
) -> Any:
    from tnavigator.modules.planning.application.plans import BuildOptions  # noqa: PLC0415

    return BuildOptions(candidate_opportunity_ids, tuple(exclude_opportunity_ids), hours_per_week)


async def build_draft(
    session: AsyncSession,
    user_id: uuid.UUID,
    *,
    strategy: Strategy,
    candidate_opportunity_ids: Sequence[uuid.UUID] | None = None,
    exclude_opportunity_ids: Sequence[uuid.UUID] = (),
    hours_per_week: int | None = None,
) -> PlanDraft:
    """Builds and checks a plan for the active goal without storing it.

    This is how a plan gets fixed: read ``errors``, then call again with other candidates,
    with an opportunity excluded, or with more hours. Candidates default to everything
    published in the catalog.
    """
    from tnavigator.modules.planning.application import plans  # noqa: PLC0415

    report = await plans.build_draft(
        session,
        user_id,
        strategy=strategy,
        options=_options(candidate_opportunity_ids, exclude_opportunity_ids, hours_per_week),
    )
    served = report.draft.graph.served_variants()
    new = report.draft.new_keys
    return PlanDraft(
        strategy=report.strategy,
        steps=tuple(
            DraftStep(
                step_id=None if s.key in new else s.key,
                opportunity_id=stored_opportunity_id(s.opportunity_id, s.kind),
                kind=s.kind,
                title=s.title,
                status=s.status,
                week_start=s.week_start,
                week_end=s.week_end,
                deadline_on=s.deadline_on,
                hours_planned=s.hours_planned,
                priority=s.priority,
                serves_variant_ids=served.get(s.key, ()),
            )
            for s in report.draft.graph.steps
        ),
        errors=report.errors,
        metrics=report.metrics,
        uncovered=report.draft.uncovered,
        unconfirmed=report.draft.unconfirmed,
    )


def recommendation_check(draft: PlanDraft) -> RecommendationCheck:
    """What the check by code says about a draft route: feasible, needs clarification or infeasible.

    For the "feasible recommendations" metric: the agent reports every route it proposes, before
    the ones that did not pass are dropped.
    """
    return check_recommendation(
        steps=len(draft.steps),
        error_codes=(error.code.value for error in draft.errors),
        unconfirmed_facts=len(draft.unconfirmed),
        hours_unknown=len(draft.metrics.get("hours_unknown") or ()),
        uncovered=len(draft.uncovered),
    )


async def propose_version(
    session: AsyncSession,
    user_id: uuid.UUID,
    *,
    strategy: Strategy,
    candidate_opportunity_ids: Sequence[uuid.UUID] | None = None,
    exclude_opportunity_ids: Sequence[uuid.UUID] = (),
    hours_per_week: int | None = None,
    summary: str | None = None,
    risk: str | None = None,
    agent_run_id: uuid.UUID | None = None,
) -> PlanVersion:
    """Builds, checks and stores one proposed version of the plan.

    Raises ``PlanInvalidError`` (its ``errors`` say what to fix) when the plan does not pass
    the check: a plan that did not pass is never stored. ``summary`` and ``risk`` are the
    agent's words; without a summary a short one is written from the metrics.
    """
    from tnavigator.modules.planning.application import plans  # noqa: PLC0415

    row = await plans.propose_version(
        session,
        user_id,
        strategy=strategy,
        options=_options(candidate_opportunity_ids, exclude_opportunity_ids, hours_per_week),
        summary=summary,
        risk=risk,
        agent_run_id=agent_run_id,
    )
    return await _version(session, row)


async def propose_strategies(
    session: AsyncSession,
    user_id: uuid.UUID,
    *,
    strategies: Sequence[Strategy] | None = None,
    candidate_opportunity_ids: Sequence[uuid.UUID] | None = None,
    exclude_opportunity_ids: Sequence[uuid.UUID] = (),
    hours_per_week: int | None = None,
) -> Proposals:
    """Proposes the routes to compare: exams, olympiads and both for a university goal.

    Earlier undecided proposals are superseded. A strategy whose plan is empty, repeats another
    one or does not pass the check is returned in ``skipped`` with the reason.
    """
    from tnavigator.modules.planning.application import plans  # noqa: PLC0415

    found = await plans.propose_strategies(
        session,
        user_id,
        strategies=strategies,
        options=_options(candidate_opportunity_ids, exclude_opportunity_ids, hours_per_week),
    )
    return Proposals(tuple([await _version(session, row) for row in found.versions]), found.skipped)


async def accept_version(
    session: AsyncSession, user_id: uuid.UUID, plan_version_id: uuid.UUID, *, based_on_number: int | None
) -> PlanVersion:
    """Makes a proposed version the accepted one.

    ``based_on_number`` is the number of the accepted version the person was looking at, ``None``
    when there was none. ``PlanVersionStaleError`` when the accepted version has changed since.
    """
    from tnavigator.modules.planning.application import plans  # noqa: PLC0415

    row = await plans.accept_version(session, user_id, plan_version_id, based_on_number=based_on_number)
    return await _version(session, row)


async def reject_version(session: AsyncSession, user_id: uuid.UUID, plan_version_id: uuid.UUID) -> PlanVersion:
    from tnavigator.modules.planning.application import plans  # noqa: PLC0415

    return await _version(session, await plans.reject_version(session, user_id, plan_version_id))


async def validate_version(session: AsyncSession, plan_version_id: uuid.UUID) -> tuple[PlanError, ...]:
    """Checks a stored version against the catalog and the profile as they are now."""
    from tnavigator.modules.planning.application import plans  # noqa: PLC0415

    return await plans.validate_version(session, plan_version_id)


async def supersede_proposals(session: AsyncSession, user_id: uuid.UUID) -> int:
    """Withdraws the undecided proposals of the active goal's plan, the way ``propose_strategies`` does.

    For a caller that stores its routes one by one with ``propose_version``. Returns how many were withdrawn.
    """
    from tnavigator.modules.planning.application import plans  # noqa: PLC0415

    return await plans.supersede_proposals(session, user_id)


async def describe_version(
    session: AsyncSession,
    plan_version_id: uuid.UUID,
    *,
    summary: str | None = None,
    risk: str | None = None,
    agent_run_id: uuid.UUID | None = None,
) -> PlanVersion:
    """Writes the agent's words into a stored version: the summary, the risk (``metrics["risk"]``) and its run.

    Steps, schedule and status stay as they are. An argument left ``None`` keeps the stored value.
    ``PlanVersionNotFoundError`` when there is no such version.
    """
    from tnavigator.modules.planning.application import plans  # noqa: PLC0415

    row = await plans.describe_version(session, plan_version_id, summary=summary, risk=risk, agent_run_id=agent_run_id)
    return await _version(session, row)


async def replan(
    session: AsyncSession,
    plan_id: uuid.UUID,
    event: ReplanEvent,
    *,
    trigger_event_id: uuid.UUID | None = None,
    reason: str | None = None,
    source_url: str | None = None,
    candidate_opportunity_ids: Sequence[uuid.UUID] | None = None,
    auto_apply: bool = True,
) -> ReplanOutcome:
    """Rebuilds the accepted plan after an event.

    Only future steps the event affects are recalculated. Finished steps and results are never
    removed; a step in progress stays while it leads to a variant, otherwise it becomes
    ``not_needed`` when the person accepts the new version.

    The outcome is ``no_change``, ``proposed`` (a new version waits for the person),
    ``auto_applied`` (only dates moved: the new version is already accepted, notify the person)
    or ``invalid`` (the rebuilt plan did not pass the check; nothing is stored).
    """
    from tnavigator.modules.planning.application import plans  # noqa: PLC0415

    outcome = await plans.replan_plan(
        session,
        plan_id,
        event,
        trigger_event_id=trigger_event_id,
        reason=reason,
        source_url=source_url,
        candidate_ids=candidate_opportunity_ids,
        auto_apply=auto_apply,
    )
    version = await _version(session, outcome.version) if outcome.version else None
    return ReplanOutcome(outcome.resolution, version, outcome.errors)


# --- admission ----------------------------------------------------------------------------------------


async def get_admission(session: AsyncSession, user_id: uuid.UUID) -> list[VariantAdmission]:
    """For every program of the active goal: the person's total, last year's passing score and the gap."""
    from tnavigator.modules.planning.application import admission  # noqa: PLC0415

    return await admission.get_admission(session, user_id)


async def what_if(
    session: AsyncSession, user_id: uuid.UUID, *, subject: str, delta: int, exam_kind: str = "ege"
) -> WhatIf:
    """Shifts one subject's score in steps of 5 and shows the gap of every program before and after.

    Reads only: nothing is written to the profile, the plan or the catalog.
    """
    from tnavigator.modules.planning.application import admission  # noqa: PLC0415

    scenario, _ = await admission.run_what_if(session, user_id, subject=subject, delta=delta, exam_kind=exam_kind)
    return scenario
