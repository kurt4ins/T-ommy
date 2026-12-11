"""Versions of a plan: what changed between two of them, their metrics, and the rebuild after an event."""

import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date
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


def diff_graphs(old: PlanGraph | None, new: PlanGraph, *, not_needed: Sequence[uuid.UUID] = ()) -> dict[str, Any]:
    """What a new version changes against the one it is based on, ready to be stored as JSON."""
    before = old.by_key() if old else {}
    after = new.by_key()
    moved = [
        {"step_id": str(key), "title": step.title, "from": _schedule(before[key]), "to": _schedule(step)}
        for key, step in after.items()
        if key in before and _schedule(before[key]) != _schedule(step)
    ]
    moved_ids = {entry["step_id"] for entry in moved}
    return {
        "added": [{"step_id": str(k), "title": s.title} for k, s in after.items() if k not in before],
        "removed": [
            {"step_id": str(k), "title": s.title, "status": s.status.value} for k, s in before.items() if k not in after
        ],
        "moved": moved,
        "kept": [str(k) for k in after if k in before and str(k) not in moved_ids],
        "preserved_done": [str(k) for k, s in after.items() if s.status is StepStatus.DONE],
        "not_needed": [str(k) for k in not_needed],
    }


def is_unchanged(diff: Mapping[str, Any]) -> bool:
    return not (diff["added"] or diff["removed"] or diff["moved"] or diff["not_needed"])


def is_pure_reschedule(diff: Mapping[str, Any]) -> bool:
    """Only dates moved: no step appeared, disappeared or lost its purpose."""
    return bool(diff["moved"]) and not (diff["added"] or diff["removed"] or diff["not_needed"])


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
        "hours_per_week": {
            "capacity": draft.hours_per_week,
            "max": round(max(loads.values(), default=0.0), 1),
            "average": round(sum(loads.values()) / len(loads), 1) if loads else 0.0,
        },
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
        "unconfirmed_facts": [
            {"kind": f.kind.value, "ref_id": str(f.ref_id), "title": f.title, "detail": f.detail}
            for f in draft.unconfirmed
        ],
        "uncovered": [
            {"kind": n.kind.value, "variant_id": str(n.variant_id) if n.variant_id else None, "subject": n.subject}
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
    return build_plan(
        replace(
            request,
            hours_per_week=hours if isinstance(hours, int) else request.hours_per_week,
            keep_schedule=frozenset(s.key for s in current.steps if s.key not in affected),
            preferred=frozenset(s.opportunity_id for s in current.steps if s.opportunity_id is not None),
        )
    )
