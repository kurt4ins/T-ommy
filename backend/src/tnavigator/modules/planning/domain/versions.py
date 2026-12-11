"""Versions of a plan: what changed between two of them, their metrics, and the rebuild after an event."""

import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from enum import StrEnum
from typing import Any

from tnavigator.modules.planning.domain.builder import BuildRequest, PlanDraft, build_plan
from tnavigator.modules.planning.domain.facts import OpportunityFacts, week_of
from tnavigator.modules.planning.domain.graph import GraphStep, PlanGraph
from tnavigator.modules.planning.domain.values import StepStatus

EVENT_TIME_CHANGED = "time_changed"
NEAREST_DEADLINES = 3


@dataclass(frozen=True, slots=True)
class ReplanEvent:
    """Something that happened and may change the plan. Mirrors a row of ``events``."""

    type: str
    opportunity_id: uuid.UUID | None = None
    program_id: uuid.UUID | None = None
    step_id: uuid.UUID | None = None
    payload: Mapping[str, Any] = field(default_factory=dict)


def _schedule(step: GraphStep) -> dict[str, Any]:
    return {
        "week_start": step.week_start.isoformat(),
        "week_end": step.week_end.isoformat(),
        "deadline_on": step.deadline_on.isoformat() if step.deadline_on else None,
        "hours_planned": step.hours_planned,
    }


def _phrase(step: GraphStep) -> str:
    """The schedule of a step in words, for the "was" and "now" of a change."""
    last_day = step.week_end + timedelta(days=6)
    weeks = f"{step.week_start:%d.%m}–{last_day:%d.%m.%Y}"
    return f"{weeks}, срок {step.deadline_on:%d.%m.%Y}" if step.deadline_on else weeks


class DiffKind(StrEnum):
    ADDED = "added"
    REMOVED = "removed"
    MOVED = "moved"
    NOT_NEEDED = "not_needed"


def diff_graphs(old: PlanGraph | None, new: PlanGraph, *, not_needed: Sequence[uuid.UUID] = ()) -> dict[str, Any]:
    """What a new version changes against the one it is based on and what it keeps, ready to be stored as JSON.

    ``changed`` lists steps that were added, removed, moved in time or are not needed for the goal
    anymore; ``kept`` lists the steps that stay exactly as they were, finished ones among them.
    """
    before = old.by_key() if old else {}
    after = new.by_key()

    def entry(step: GraphStep, kind: DiffKind, was: GraphStep | None, now: GraphStep | None) -> dict[str, Any]:
        return {
            "step_id": str(step.key),
            "title": step.title,
            "kind": kind.value,
            "before": _phrase(was) if was else None,
            "after": _phrase(now) if now else None,
            "from": _schedule(was) if was else None,
            "to": _schedule(now) if now else None,
        }

    changed: list[dict[str, Any]] = []
    kept: list[dict[str, Any]] = []
    for key, step in after.items():
        if key not in before:
            changed.append(entry(step, DiffKind.ADDED, None, step))
        elif _schedule(before[key]) != _schedule(step):
            changed.append(entry(step, DiffKind.MOVED, before[key], step))
        else:
            kept.append({"step_id": str(key), "title": step.title, "status": step.status.value})
    for key, step in before.items():
        if key not in after:
            kind = DiffKind.NOT_NEEDED if key in not_needed else DiffKind.REMOVED
            changed.append(entry(step, kind, step, None))
    order = list(DiffKind)
    changed.sort(key=lambda e: (order.index(DiffKind(e["kind"])), e["title"], e["step_id"]))
    return {"changed": changed, "kept": kept}


def changes_of(diff: Mapping[str, Any], kind: DiffKind) -> list[dict[str, Any]]:
    return [entry for entry in diff["changed"] if entry["kind"] == kind]


def is_unchanged(diff: Mapping[str, Any]) -> bool:
    return not diff["changed"]


def is_pure_reschedule(diff: Mapping[str, Any]) -> bool:
    """Only dates moved: no step appeared, disappeared or lost its purpose."""
    return bool(diff["changed"]) and all(entry["kind"] == DiffKind.MOVED for entry in diff["changed"])


def compute_metrics(
    draft: PlanDraft,
    graph: PlanGraph,
    *,
    opportunities: Mapping[uuid.UUID, OpportunityFacts],
    today: date,
    previous: PlanGraph | None = None,
) -> dict[str, Any]:
    """Numbers to compare strategies by, ready to be stored as JSON. ``graph`` is the draft's graph with final ids."""
    loads = graph.week_loads(since=week_of(today))
    open_steps = [s for s in graph.steps if not s.finished]
    shared = [s for s in graph.steps if s.serves_variants_count > 1]
    upcoming = sorted(
        (s for s in open_steps if s.deadline_on is not None and s.deadline_on >= today),
        key=lambda s: (s.deadline_on or date.max, s.title),
    )
    unknown_hours = _unknown_hours(draft)
    metrics: dict[str, Any] = {
        # The busiest week: this is the number strategies are compared by.
        "hours_per_week": round(max(loads.values(), default=0.0), 1),
        "hours_per_week_average": round(sum(loads.values()) / len(loads), 1) if loads else 0.0,
        "hours_per_week_capacity": draft.hours_per_week,
        "total_hours": sum(s.hours_planned for s in open_steps),
        "money": sum(
            opportunities[s.opportunity_id].price or 0
            for s in open_steps
            if s.opportunity_id is not None and s.opportunity_id in opportunities
        ),
        "steps_total": len(graph.steps),
        "shared_steps": len(shared),
        "shared_step_share": round(len(shared) / len(graph.steps), 2) if graph.steps else 0.0,
        "nearest_deadlines": [
            {
                "step_id": str(s.key),
                "title": s.title,
                "deadline_on": s.deadline_on.isoformat() if s.deadline_on else None,
            }
            for s in upcoming[:NEAREST_DEADLINES]
        ],
        "unconfirmed_facts": [f"{f.title}: {f.detail}" for f in draft.unconfirmed],
        "unconfirmed_fact_details": [
            {"kind": f.kind.value, "ref_id": str(f.ref_id), "title": f.title, "detail": f.detail}
            for f in draft.unconfirmed
        ],
        "uncovered": [
            {
                "kind": n.kind.value,
                "variant_id": str(n.variant_id) if n.variant_id else None,
                "subject": n.subject,
                "level": n.level,
            }
            for n in draft.uncovered
        ],
        "hours_unknown": [str(s.key) for s in graph.steps if s.opportunity_id in unknown_hours],
    }
    if previous is not None:
        kept = graph.by_key()
        done = [s for s in previous.steps if s.status is StepStatus.DONE]
        started = [s for s in previous.steps if s.status is StepStatus.IN_PROGRESS]
        metrics["preserved_progress"] = {
            "done_before": len(done),
            "done_kept": sum(1 for s in done if s.key in kept),
            "share": round(sum(1 for s in done if s.key in kept) / len(done), 2) if done else 1.0,
            "in_progress_before": len(started),
            "in_progress_kept": sum(1 for s in started if s.key in kept),
        }
    return metrics


def _unknown_hours(draft: PlanDraft) -> set[uuid.UUID]:
    """Opportunities whose effort is unknown. New steps change their key when stored, the opportunity does not."""
    by_key = draft.graph.by_key()
    return {o for key in draft.hours_unknown if (o := by_key[key].opportunity_id) is not None}


def affected_steps(
    current: PlanGraph,
    event: ReplanEvent,
    *,
    request: BuildRequest,
) -> frozenset[uuid.UUID]:
    """Steps the event touches, with everything that comes after them. Only these are recalculated."""
    programs = {v.id: v.program.id for v in request.variants if v.program is not None}
    catalog = {o.id: o for o in request.candidates}
    touched: set[uuid.UUID] = set()
    if event.type == EVENT_TIME_CHANGED:
        touched.update(s.key for s in current.steps)
    for step in current.steps:
        opportunity = catalog.get(step.opportunity_id) if step.opportunity_id else None
        named = step.key == event.step_id or (
            step.opportunity_id is not None and step.opportunity_id == event.opportunity_id
        )
        # A date that differs from the catalog has moved, whatever the event says.
        moved = opportunity is not None and opportunity.due_on != step.deadline_on
        if named or moved:
            touched.add(step.key)
    for link in current.links:
        gone = link.variant_id not in programs and all(v.id != link.variant_id for v in request.variants)
        if gone or (event.program_id is not None and programs.get(link.variant_id) == event.program_id):
            touched.add(link.step_key)
    return current.descendants(frozenset(touched))


def replan(request: BuildRequest, current: PlanGraph, event: ReplanEvent) -> PlanDraft:
    """A new plan after an event that changes only the future steps the event affects.

    ``request`` describes the goal as it is now and lists the plan's steps in ``existing``.
    Finished steps and their results stay. A step in progress stays while it leads to at least
    one variant, otherwise it is returned in ``PlanDraft.not_needed``. Steps the event does not
    touch keep their weeks.
    """
    affected = affected_steps(current, event, request=request)
    hours = event.payload.get("hours_per_week") if event.type == EVENT_TIME_CHANGED else None
    draft = build_plan(
        replace(
            request,
            hours_per_week=hours if isinstance(hours, int) else request.hours_per_week,
            keep_schedule=frozenset(s.key for s in current.steps if s.key not in affected),
            preferred=frozenset(s.opportunity_id for s in current.steps if s.opportunity_id is not None),
        )
    )
    return _with_done_steps(draft, current, request)


def _with_done_steps(draft: PlanDraft, current: PlanGraph, request: BuildRequest) -> PlanDraft:
    """A done or failed step stays in the plan even when nothing in the new plan needs it any more.

    The builder keeps a finished step only while it leads to a variant. What the person has
    already done or tried is their history: it stays where it was, with no hours left to spend.
    """
    history = {s.id: s.status for s in request.existing if s.status in (StepStatus.DONE, StepStatus.FAILED)}
    kept = draft.graph.by_key()
    lost = tuple(
        replace(step, status=history[step.key], priority=0, serves_variants_count=0)
        for step in current.steps
        if step.key in history and step.key not in kept
    )
    if not lost:
        return draft
    steps = sorted((*draft.graph.steps, *lost), key=lambda s: (s.week_start, s.title, str(s.key)))
    return replace(draft, graph=replace(draft.graph, steps=tuple(steps)))
