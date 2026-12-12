"""Versions of a plan: proposing strategies, accepting or rejecting them, and rebuilding after an event."""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from tnavigator import analytics
from tnavigator.modules.catalog import interface as catalog
from tnavigator.modules.planning.application.context import (
    PlanningContext,
    existing_steps,
    load_context,
    load_goal_context,
)
from tnavigator.modules.planning.domain.benefit_gaps import describe
from tnavigator.modules.planning.domain.builder import (
    BuildRequest,
    ExistingStep,
    FactKind,
    NeedKind,
    PlanDraft,
    build_plan,
)
from tnavigator.modules.planning.domain.errors import (
    GoalNotFoundError,
    PlanInvalidError,
    PlanVersionNotFoundError,
    PlanVersionNotProposedError,
    PlanVersionStaleError,
)
from tnavigator.modules.planning.domain.graph import PlanGraph
from tnavigator.modules.planning.domain.ownprep import OWN_PREP_KIND, stored_opportunity_id
from tnavigator.modules.planning.domain.recommendations import check_recommendation
from tnavigator.modules.planning.domain.seasons import LAST_GRADE, SCHOOL_TRACK
from tnavigator.modules.planning.domain.validation import PlanError, PlanErrorCode, SkippedStrategy, validate_plan
from tnavigator.modules.planning.domain.values import (
    Feasibility,
    GoalType,
    PlanVersionStatus,
    ReplanResolution,
    SkipReason,
    StepStatus,
    Strategy,
)
from tnavigator.modules.planning.domain.versions import (
    DiffKind,
    ReplanEvent,
    changes_of,
    compute_metrics,
    diff_graphs,
    is_pure_reschedule,
    is_unchanged,
    replan,
)
from tnavigator.modules.planning.infrastructure import repository
from tnavigator.modules.planning.infrastructure.models import (
    PlanModel,
    PlanVersionModel,
    PlanVersionStepModel,
    StepEdgeModel,
    StepModel,
    StepVariantLinkModel,
)

DEFAULT_STRATEGIES: dict[GoalType, tuple[Strategy, ...]] = {
    GoalType.UNIVERSITY: (Strategy.EXAMS, Strategy.OLYMPIADS, Strategy.COMBINED),
    GoalType.INTERNSHIP: (Strategy.COMBINED,),
    GoalType.EXPLORATION: (Strategy.CUSTOM,),
}

_STRATEGY_NAMES = {
    Strategy.EXAMS: "Через экзамены",
    Strategy.OLYMPIADS: "Через олимпиады",
    Strategy.COMBINED: "Комбинированный маршрут",
    Strategy.CUSTOM: "Свой маршрут",
}

_EVENT_REASONS = {
    "deadline_moved": "Сдвинулся срок",
    "rule_changed": "Изменились условия",
    "step_result": "Ты отметил результат шага",
    "time_changed": "Изменилось время, которое у тебя есть в неделю",
    "deadline_missed": "Прошёл срок шага",
    "goal_changed": "Изменилась цель",
}


@dataclass(frozen=True, slots=True)
class BuildOptions:
    """Knobs of one build, used by the agent to fix a plan that did not pass the check."""

    candidate_ids: Sequence[uuid.UUID] | None = None
    """Opportunities to choose from. ``None`` means everything published in the catalog."""
    excluded_ids: Sequence[uuid.UUID] = ()
    hours_per_week: int | None = None
    """Plans with this many hours instead of the profile's, for "add hours"."""


@dataclass(frozen=True, slots=True)
class DraftReport:
    """A plan that is not stored: what the builder made and what the check says about it."""

    strategy: Strategy
    draft: PlanDraft
    errors: tuple[PlanError, ...]
    metrics: dict[str, Any]


@dataclass(frozen=True, slots=True)
class Proposals:
    versions: tuple[PlanVersionModel, ...]
    skipped: tuple[SkippedStrategy, ...]


@dataclass(frozen=True, slots=True)
class ReplanOutcome:
    resolution: ReplanResolution
    version: PlanVersionModel | None = None
    errors: tuple[PlanError, ...] = field(default=())


def _request(
    context: PlanningContext, strategy: Strategy, options: BuildOptions, existing: Sequence[ExistingStep]
) -> BuildRequest:
    return BuildRequest(
        goal_type=context.goal_type,
        strategy=strategy,
        variants=context.targets,
        person=context.person,
        candidates=tuple(context.opportunities.values()),
        today=context.today,
        hours_per_week=options.hours_per_week,
        target_date=context.goal.target_date,
        admission_year=context.admission_year,
        existing=tuple(existing),
        # A fresh strategy may move planned steps, but not what is started or finished.
        keep_schedule=frozenset(s.id for s in existing if s.status is not StepStatus.PLANNED),
        excluded=context.excluded | frozenset(options.excluded_ids),
        preferred=context.preferred,
        skill_names=catalog.SKILL_VOCABULARY,
    )


def _check(context: PlanningContext, draft: PlanDraft) -> tuple[PlanError, ...]:
    return tuple(
        validate_plan(
            draft.graph,
            opportunities=context.opportunities,
            person=context.person_with_steps,
            today=context.today,
            hours_per_week=draft.hours_per_week,
            open_gaps=_open_gaps(context, [(n.kind.value, n.variant_id, n.subject) for n in draft.uncovered]),
        )
    )


def _open_gaps(
    context: PlanningContext, uncovered: Sequence[tuple[str, uuid.UUID | None, str | None]]
) -> set[tuple[uuid.UUID, str]]:
    """Skills of the goal's own opportunities that the plan itself reports as not covered by the catalog."""
    targets = {v.id: v.opportunity_id for v in context.variants}
    return {
        (opportunity_id, code)
        for kind, variant_id, code in uncovered
        if kind == NeedKind.SKILL and code is not None and variant_id is not None
        if (opportunity_id := targets.get(variant_id)) is not None
    }


async def _base_graph(session: AsyncSession, context: PlanningContext) -> PlanGraph | None:
    if context.accepted is None:
        return None
    return await repository.load_graph(session, context.accepted.id, context.steps)


async def build_draft(
    session: AsyncSession, user_id: uuid.UUID, *, strategy: Strategy, options: BuildOptions | None = None
) -> DraftReport:
    """Builds a plan for the person's active goal and checks it, without storing anything."""
    options = options or BuildOptions()
    context = await load_context(session, user_id, candidate_ids=options.candidate_ids)
    draft = build_plan(_request(context, strategy, options, await existing_steps(session, context)))
    metrics = _metrics(context, draft, draft.graph, previous=await _base_graph(session, context))
    return DraftReport(strategy, draft, _check(context, draft), metrics)


def _benefit_gaps(context: PlanningContext, draft: PlanDraft) -> tuple[str, ...]:
    """Why the programs the olympiads did not cover have no olympiad route, in words for the person."""
    person = context.person
    return describe(draft.benefit_gaps, last_grade=person.track == SCHOOL_TRACK and person.grade >= LAST_GRADE)


def _metrics(
    context: PlanningContext, draft: PlanDraft, graph: PlanGraph, *, previous: PlanGraph | None
) -> dict[str, Any]:
    metrics = compute_metrics(draft, graph, opportunities=context.opportunities, today=context.today, previous=previous)
    gaps = _benefit_gaps(context, draft)
    if gaps:
        metrics["benefit_gaps"] = list(gaps)
    return metrics


def _summary(strategy: Strategy, metrics: dict[str, Any], *, variants: int) -> str:
    steps = metrics["steps_total"]
    if steps and len(metrics.get("hours_unknown") or ()) >= steps:
        # Every step's hours are unknown: "up to 0 h a week" would read as no work at all.
        hours = "часы на них пока не оценены"
    else:
        hours = f"до {metrics['hours_per_week']:g} ч в неделю"
    summary = f"{_STRATEGY_NAMES[strategy]}: шагов {steps}, {hours}"
    if variants < 2:  # noqa: PLR2004 - a step is shared between two variants or more
        # With one variant no step can serve several: "0% shared" would read as a bad mark.
        return summary
    return f"{summary}, общих шагов {round(metrics['shared_step_share'] * 100)}%"


def _replan_summary(reason: str, diff: dict[str, Any]) -> str:
    counts = {kind: len(changes_of(diff, kind)) for kind in DiffKind}
    return (
        f"{reason}. Добавлено шагов: {counts[DiffKind.ADDED]}, "
        f"убрано: {counts[DiffKind.REMOVED] + counts[DiffKind.NOT_NEEDED]}, "
        f"перенесено: {counts[DiffKind.MOVED]}, без изменений: {len(diff['kept'])}"
    )


def _overload_note(overload: dict[str, Any]) -> str:
    enough = overload["enough_hours_per_week"]
    back = f"вернуть часы (хватит {enough} в неделю)" if enough else "добавить часы"
    return (
        f"В {overload['capacity']} ч в неделю прежний план не помещается, поэтому убрано: "
        f"{', '.join(overload['dropped'])}. Другие выходы: {back} или убрать вариант цели"
    )


@dataclass(frozen=True, slots=True)
class _VersionExtras:
    """What comes with a version besides the plan itself."""

    summary: str | None = None
    risk: str | None = None
    reason: str | None = None
    source_url: str | None = None
    trigger_event_id: uuid.UUID | None = None
    agent_run_id: uuid.UUID | None = None
    overload: dict[str, Any] | None = None
    """Set when steps were taken out because the rebuilt plan did not fit the person's hours."""


async def _store(
    session: AsyncSession, context: PlanningContext, draft: PlanDraft, extras: _VersionExtras
) -> PlanVersionModel:
    """Writes a checked draft as a new proposed version. Steps the plan already has are reused, never copied."""
    by_key = draft.graph.by_key()
    created: dict[uuid.UUID, uuid.UUID] = {}
    for key in sorted(draft.new_keys, key=str):
        step = StepModel(
            plan_id=context.plan.id,
            opportunity_id=stored_opportunity_id(by_key[key].opportunity_id, by_key[key].kind),
            kind=by_key[key].kind,
            title=by_key[key].title,
            status=StepStatus.PLANNED,
        )
        session.add(step)
        await session.flush()
        created[key] = step.id
    graph = draft.graph.rekeyed(created)

    base = await _base_graph(session, context)
    diff = diff_graphs(base, graph, not_needed=draft.not_needed)
    diff |= {
        # The accepted version this proposal was built on: accepting checks that it is still the accepted one.
        "base_version": context.accepted.number if context.accepted else None,
        "reason": extras.reason,
        "source_url": extras.source_url,
    }
    metrics = _metrics(context, draft, graph, previous=base)
    if extras.risk is not None:
        metrics["risk"] = extras.risk
    summary = extras.summary or (
        _replan_summary(extras.reason, diff)
        if extras.reason
        else _summary(draft.strategy, metrics, variants=len(context.targets))
    )
    turned_down = [fact.detail for fact in draft.unconfirmed if fact.kind is FactKind.TARGET]
    if extras.reason and turned_down:
        summary = f"{summary}. {turned_down[0]}"
    if extras.overload is not None:
        metrics["overload"] = extras.overload
        summary = f"{summary}. {_overload_note(extras.overload)}"
    version = PlanVersionModel(
        plan_id=context.plan.id,
        number=await repository.next_version_number(session, context.plan.id),
        strategy=draft.strategy,
        status=PlanVersionStatus.PROPOSED,
        # Conditional: the plan relies on a fact that is not confirmed for the current year.
        feasibility=Feasibility.CONDITIONAL if draft.unconfirmed else Feasibility.CONFIRMED,
        trigger_event_id=extras.trigger_event_id,
        summary=summary,
        diff=diff,
        metrics=metrics,
        agent_run_id=extras.agent_run_id,
    )
    session.add(version)
    await session.flush()
    session.add_all(
        PlanVersionStepModel(
            plan_version_id=version.id,
            step_id=step.key,
            week_start=step.week_start,
            week_end=step.week_end,
            deadline_on=step.deadline_on,
            hours_planned=step.hours_planned,
            priority=step.priority,
            serves_variants_count=step.serves_variants_count,
        )
        for step in graph.steps
    )
    session.add_all(
        StepEdgeModel(plan_version_id=version.id, from_step_id=e.from_key, to_step_id=e.to_key, reason=e.reason)
        for e in graph.edges
    )
    own = {step.key: step.kind == OWN_PREP_KIND for step in graph.steps}
    session.add_all(
        StepVariantLinkModel(
            plan_version_id=version.id,
            step_id=link.step_key,
            goal_variant_id=link.variant_id,
            # An outcome of own preparation is not a catalog record.
            outcome_id=None if own[link.step_key] else link.outcome_id,
        )
        for link in graph.links
    )
    await session.flush()
    return version


async def propose_version(
    session: AsyncSession,
    user_id: uuid.UUID,
    *,
    strategy: Strategy,
    options: BuildOptions | None = None,
    summary: str | None = None,
    risk: str | None = None,
    agent_run_id: uuid.UUID | None = None,
) -> PlanVersionModel:
    """Builds, checks and stores one proposed version. Raises ``PlanInvalidError`` with the errors to fix."""
    options = options or BuildOptions()
    context = await load_context(session, user_id, candidate_ids=options.candidate_ids)
    draft = build_plan(_request(context, strategy, options, await existing_steps(session, context)))
    errors = _check(context, draft)
    if errors:
        raise PlanInvalidError(errors)
    return await _store(session, context, draft, _VersionExtras(summary=summary, risk=risk, agent_run_id=agent_run_id))


def _report_check(
    session: AsyncSession, user_id: uuid.UUID, strategy: Strategy, draft: PlanDraft, errors: Sequence[PlanError]
) -> None:
    """Every route made by catalog rules goes to the "feasible recommendations" metric, before the filter."""
    check = check_recommendation(
        steps=len(draft.graph.steps),
        error_codes=(error.code.value for error in errors),
        unconfirmed_facts=len(draft.unconfirmed),
        hours_unknown=len(draft.hours_unknown),
        uncovered=len(draft.uncovered),
    )
    analytics.capture_after_commit(
        session,
        user_id,
        analytics.RECOMMENDATION_VALIDATED,
        {"source": "catalog", "strategy": strategy.value, **check.properties()},
    )


async def propose_strategies(
    session: AsyncSession,
    user_id: uuid.UUID,
    *,
    strategies: Sequence[Strategy] | None = None,
    options: BuildOptions | None = None,
) -> Proposals:
    """Proposes the routes to compare: by default exams, olympiads and both for a university goal.

    A strategy is skipped when its plan is empty, repeats another one or does not pass the check;
    the reason comes back with the errors. Earlier proposals that were not decided on are superseded.
    """
    options = options or BuildOptions()
    context = await load_context(session, user_id, candidate_ids=options.candidate_ids)
    existing = await existing_steps(session, context)
    for old in await repository.list_versions(session, context.plan.id, status=PlanVersionStatus.PROPOSED):
        old.status = PlanVersionStatus.SUPERSEDED
    versions: list[PlanVersionModel] = []
    skipped: list[SkippedStrategy] = []
    seen: set[frozenset[uuid.UUID | None]] = set()
    for strategy in strategies or DEFAULT_STRATEGIES[context.goal_type]:
        draft = build_plan(_request(context, strategy, options, existing))
        chosen = frozenset(step.opportunity_id for step in draft.graph.steps)
        errors = _check(context, draft)
        if not draft.graph.steps:
            gaps = _benefit_gaps(context, draft)
            skipped.append(SkippedStrategy(strategy, SkipReason.EMPTY, detail=". ".join(gaps) or None))
            continue
        if chosen in seen:
            skipped.append(SkippedStrategy(strategy, SkipReason.DUPLICATE))
            continue
        _report_check(session, user_id, strategy, draft, errors)
        if errors:
            skipped.append(SkippedStrategy(strategy, SkipReason.INVALID, errors))
        else:
            seen.add(chosen)
            versions.append(await _store(session, context, draft, _VersionExtras()))
            # The next strategy reuses the steps this one has just created: one opportunity, one step of the plan.
            context = replace(context, steps=tuple(await repository.list_steps(session, context.plan.id)))
            existing = await existing_steps(session, context)
    return Proposals(tuple(versions), tuple(skipped))


async def _owned_version(
    session: AsyncSession, user_id: uuid.UUID, version_id: uuid.UUID
) -> tuple[PlanModel, PlanVersionModel]:
    version = await repository.get_version(session, version_id)
    if version is None or await repository.get_plan_owner(session, version.plan_id) != user_id:
        raise PlanVersionNotFoundError
    plan = await repository.get_plan(session, version.plan_id, lock=True)
    if plan is None:
        raise PlanVersionNotFoundError
    await session.refresh(version)
    return plan, version


async def _make_accepted(session: AsyncSession, plan: PlanModel, version: PlanVersionModel) -> None:
    for other in await repository.list_versions(session, plan.id):
        if other.id != version.id and other.status in (PlanVersionStatus.ACCEPTED, PlanVersionStatus.PROPOSED):
            other.status = PlanVersionStatus.SUPERSEDED
    version.status = PlanVersionStatus.ACCEPTED
    plan.accepted_version_id = version.id
    not_needed = {uuid.UUID(e["step_id"]) for e in changes_of(version.diff or {"changed": []}, DiffKind.NOT_NEEDED)}
    for step in await repository.list_steps(session, plan.id):
        # Not needed for the goal anymore; the person decides whether to finish it anyway.
        if step.id in not_needed and step.status == StepStatus.IN_PROGRESS:
            step.status = StepStatus.NOT_NEEDED
    await session.flush()


async def accept_version(
    session: AsyncSession, user_id: uuid.UUID, version_id: uuid.UUID, *, based_on_number: int | None
) -> PlanVersionModel:
    """Makes a proposed version the accepted one.

    ``based_on_number`` is the number of the accepted version the person was looking at (``None``
    when there was none). If the accepted version has changed since, or the proposal was built on
    an older one, the request is refused with ``PlanVersionStaleError`` and the person sees the fresh state.
    Accepting the already accepted version again changes nothing.
    """
    plan, version = await _owned_version(session, user_id, version_id)
    if version.status == PlanVersionStatus.ACCEPTED and plan.accepted_version_id == version.id:
        return version
    current = await repository.get_version(session, plan.accepted_version_id) if plan.accepted_version_id else None
    current_number = current.number if current else None
    if based_on_number != current_number or (version.diff or {}).get("base_version") != current_number:
        raise PlanVersionStaleError
    if version.status != PlanVersionStatus.PROPOSED:
        raise PlanVersionNotProposedError
    errors = await validate_version(session, version.id)
    if errors:
        # The catalog or the calendar moved on since the proposal was made.
        raise PlanInvalidError(errors)
    await _make_accepted(session, plan, version)
    if version.trigger_event_id is None:
        # A rebuild after an event is accepted here too, but that is not a choice between strategies.
        analytics.capture_after_commit(
            session,
            user_id,
            analytics.STRATEGY_SELECTED,
            {
                "strategy": version.strategy,
                "version_number": version.number,
                "first_plan": current is None,
                "by_agent": version.agent_run_id is not None,
                "feasibility": version.feasibility,
            },
        )
    return version


async def reject_version(session: AsyncSession, user_id: uuid.UUID, version_id: uuid.UUID) -> PlanVersionModel:
    """Declines a proposed version. The accepted one stays as it is."""
    _, version = await _owned_version(session, user_id, version_id)
    if version.status == PlanVersionStatus.REJECTED:
        return version
    if version.status != PlanVersionStatus.PROPOSED:
        raise PlanVersionNotProposedError
    version.status = PlanVersionStatus.REJECTED
    await session.flush()
    return version


async def supersede_proposals(session: AsyncSession, user_id: uuid.UUID) -> int:
    """Withdraws the proposals of the active goal's plan that were not decided on. Returns how many."""
    goal = await repository.get_active_goal(session, user_id)
    plan = await repository.get_plan_of_goal(session, goal.id) if goal else None
    if plan is None:
        return 0
    proposed = await repository.list_versions(session, plan.id, status=PlanVersionStatus.PROPOSED)
    for version in proposed:
        version.status = PlanVersionStatus.SUPERSEDED
    await session.flush()
    return len(proposed)


async def describe_version(
    session: AsyncSession,
    version_id: uuid.UUID,
    *,
    summary: str | None = None,
    risk: str | None = None,
    agent_run_id: uuid.UUID | None = None,
) -> PlanVersionModel:
    """Writes the agent's words into a stored version. The plan itself is not touched; ``None`` keeps a value."""
    version = await repository.get_version(session, version_id)
    if version is None:
        raise PlanVersionNotFoundError
    if summary is not None:
        version.summary = summary
    if risk is not None:
        # A new dict: an in-place change of a JSON column is not noticed.
        version.metrics = {**(version.metrics or {}), "risk": risk}
    if agent_run_id is not None:
        version.agent_run_id = agent_run_id
    await session.flush()
    return version


async def validate_version(session: AsyncSession, version_id: uuid.UUID) -> tuple[PlanError, ...]:
    """Checks a stored version against the catalog and the profile as they are now."""
    version = await repository.get_version(session, version_id)
    plan = await repository.get_plan(session, version.plan_id) if version else None
    goal = await repository.get_goal(session, plan.goal_id) if plan else None
    if version is None or plan is None or goal is None:
        raise PlanVersionNotFoundError
    steps = await repository.list_steps(session, plan.id)
    used = [s.opportunity_id for s in steps if s.opportunity_id is not None]
    context = await load_goal_context(session, goal, candidate_ids=used)
    graph = await repository.load_graph(session, version.id, steps)
    return tuple(
        validate_plan(
            graph,
            opportunities=context.opportunities,
            person=context.person_with_steps,
            today=context.today,
            # The version may have been built with more hours than the profile had then.
            hours_per_week=max(
                context.person.hours_per_week, (version.metrics or {}).get("hours_per_week_capacity", 0)
            ),
            open_gaps=_open_gaps(
                context,
                [
                    (n["kind"], uuid.UUID(n["variant_id"]) if n.get("variant_id") else None, n.get("subject"))
                    for n in (version.metrics or {}).get("uncovered", [])
                ],
            ),
        )
    )


async def replan_plan(
    session: AsyncSession,
    plan_id: uuid.UUID,
    event: ReplanEvent,
    *,
    trigger_event_id: uuid.UUID | None = None,
    reason: str | None = None,
    source_url: str | None = None,
    candidate_ids: Sequence[uuid.UUID] | None = None,
    auto_apply: bool = True,
) -> ReplanOutcome:
    """Rebuilds the accepted plan after an event and proposes the result as a new version.

    Only future steps the event affects are recalculated; finished steps and their results stay.
    When nothing but dates moved and ``auto_apply`` is on, the new version is accepted at once
    (the caller notifies the person). When the plan does not change, nothing is stored.
    """
    plan = await repository.get_plan(session, plan_id, lock=True)
    goal = await repository.get_goal(session, plan.goal_id) if plan else None
    if plan is None or goal is None:
        raise GoalNotFoundError
    context = await load_goal_context(session, goal, candidate_ids=candidate_ids)
    current = await _base_graph(session, context)
    if context.accepted is None or current is None:
        return ReplanOutcome(ReplanResolution.NO_CHANGE)
    request = _request(
        context, Strategy(context.accepted.strategy), BuildOptions(), await existing_steps(session, context)
    )
    draft = replan(request, current, event)
    # The same steps may now cover less of the goal (an application was turned down): the person must see it.
    covers_the_same = _uncovered(draft) == _uncovered_before(context.accepted)
    if covers_the_same and is_unchanged(diff_graphs(current, draft.graph, not_needed=draft.not_needed)):
        return ReplanOutcome(ReplanResolution.NO_CHANGE)
    errors = _check(context, draft)
    overload: dict[str, Any] | None = None
    if errors:
        lighter = _lighter_plan(context, request, current, event, errors)
        if lighter is None:
            return ReplanOutcome(ReplanResolution.INVALID, errors=errors)
        draft, overload = lighter
    extras = _VersionExtras(
        reason=reason or _EVENT_REASONS.get(event.type, "Изменились условия"),
        source_url=source_url,
        trigger_event_id=trigger_event_id,
        overload=overload,
    )
    waiting = [
        v
        for v in await repository.list_versions(session, plan.id, status=PlanVersionStatus.PROPOSED)
        if (v.diff or {}).get("reason") is not None
    ]
    async with session.begin_nested() as attempt:
        version = await _store(session, context, draft, extras)
        twin = next((v for v in waiting if _same_change(v, version)), None)
        if twin is not None:
            # Exactly this rebuild already waits for the person: one proposal, not a pile of copies.
            await attempt.rollback()
    if twin is not None:
        return ReplanOutcome(ReplanResolution.PROPOSED, twin)
    # An earlier rebuild was made before this event and does not know about it: it must not be accepted.
    for old in waiting:
        old.status = PlanVersionStatus.SUPERSEDED
    await session.flush()
    only_dates = overload is None and covers_the_same and is_pure_reschedule(version.diff or {"changed": []})
    if auto_apply and only_dates:
        await _make_accepted(session, plan, version)
        return ReplanOutcome(ReplanResolution.AUTO_APPLIED, version)
    return ReplanOutcome(ReplanResolution.PROPOSED, version)


type _Need = tuple[str, str | None, str | None, int | None]


def _uncovered(draft: PlanDraft) -> set[_Need]:
    return {(n.kind.value, str(n.variant_id) if n.variant_id else None, n.subject, n.level) for n in draft.uncovered}


def _uncovered_before(version: PlanVersionModel) -> set[_Need]:
    stored = (version.metrics or {}).get("uncovered", [])
    return {(n["kind"], n.get("variant_id"), n.get("subject"), n.get("level")) for n in stored}


def _same_change(one: PlanVersionModel, other: PlanVersionModel) -> bool:
    first, second = one.diff or {}, other.diff or {}
    same_cover = (one.metrics or {}).get("uncovered") == (other.metrics or {}).get("uncovered")
    same_steps = first.get("changed") == second.get("changed")
    return first.get("base_version") == second.get("base_version") and same_steps and same_cover


MAX_HOURS_PER_WEEK = 60


def _lighter_plan(
    context: PlanningContext,
    request: BuildRequest,
    current: PlanGraph,
    event: ReplanEvent,
    errors: Sequence[PlanError],
) -> tuple[PlanDraft, dict[str, Any]] | None:
    """A plan that fits the hours the person has, when the rebuilt one does not.

    The specification gives the person three ways out of an overloaded week: drop a variant,
    replace a step with a lighter one, add hours. This takes the second for them and names the
    others: steps that were not started are taken out one by one, those that serve the fewest
    variants and take the most hours first, and the builder puts a lighter step in their place
    where the catalog has one. Returns ``None`` when the plan fails for another reason or when
    even that does not help: then nothing is proposed.
    """
    if any(error.code is not PlanErrorCode.WEEK_OVERLOAD for error in errors):
        return None
    targets = {v.opportunity_id for v in request.variants if v.opportunity_id is not None}
    excluded = set(request.excluded)
    needed: set[uuid.UUID] = set()
    dropped: list[str] = []
    draft = replan(request, current, event)
    gaps = _skill_gaps(draft)
    while errors:
        if any(error.code is not PlanErrorCode.WEEK_OVERLOAD for error in errors):
            return None
        heavy = [
            step
            for step in draft.graph.steps
            if step.status is StepStatus.PLANNED
            and step.hours_planned > 0
            and step.opportunity_id is not None
            and step.opportunity_id not in targets
            and step.opportunity_id not in excluded
            and step.opportunity_id not in needed
        ]
        if not heavy:
            return None
        victim = min(heavy, key=lambda s: (s.serves_variants_count, -s.hours_planned, s.title, str(s.key)))
        assert victim.opportunity_id is not None  # noqa: S101 - narrowed above
        lighter = replan(replace(request, excluded=frozenset(excluded | {victim.opportunity_id})), current, event)
        if _skill_gaps(lighter) - gaps:
            # Without this step the goal would be left with a skill nothing gives: it stays.
            needed.add(victim.opportunity_id)
            continue
        excluded.add(victim.opportunity_id)
        dropped.append(victim.title)
        draft = lighter
        errors = _check(context, draft)
    if is_unchanged(diff_graphs(current, draft.graph, not_needed=draft.not_needed)):
        return None
    return draft, {
        "capacity": draft.hours_per_week,
        "dropped": dropped,
        "enough_hours_per_week": _enough_hours(context, request, current, event, draft.hours_per_week),
        "options": ["remove_variant", "replace_step", "add_hours"],
    }


def _skill_gaps(draft: PlanDraft) -> set[tuple[uuid.UUID | None, str | None]]:
    return {(need.variant_id, need.subject) for need in draft.uncovered if need.kind is NeedKind.SKILL}


def _enough_hours(
    context: PlanningContext, request: BuildRequest, current: PlanGraph, event: ReplanEvent, capacity: int
) -> int | None:
    """The fewest hours a week with which the whole plan fits, for the "add hours" way out."""
    for hours in range(capacity + 1, MAX_HOURS_PER_WEEK + 1):
        with_hours = replace(event, payload={**event.payload, "hours_per_week": hours})
        draft = replan(replace(request, hours_per_week=hours), current, with_hours)
        if not _check(context, draft):
            return hours
    return None
