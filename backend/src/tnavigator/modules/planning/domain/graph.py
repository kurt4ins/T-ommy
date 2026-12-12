"""The plan as a graph: steps with their weekly schedule, edges and links to goal variants."""

import uuid
from collections import defaultdict
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, replace
from datetime import date, timedelta

from tnavigator.modules.planning.domain.values import FINISHED_STEP_STATUSES, EdgeReason, StepStatus

WEEK = timedelta(days=7)


def weeks_between(start: date, end: date) -> Iterator[date]:
    """Mondays from ``start`` to ``end`` inclusive."""
    week = start
    while week <= end:
        yield week
        week += WEEK


@dataclass(frozen=True, slots=True)
class GraphStep:
    key: uuid.UUID
    """The step id; for a step that is not stored yet, the id of its opportunity."""
    opportunity_id: uuid.UUID | None
    kind: str
    title: str
    status: StepStatus
    week_start: date
    week_end: date
    deadline_on: date | None
    hours_planned: int
    priority: int = 0
    serves_variants_count: int = 0

    @property
    def finished(self) -> bool:
        return self.status in FINISHED_STEP_STATUSES

    @property
    def weeks(self) -> int:
        return (self.week_end - self.week_start).days // 7 + 1

    @property
    def weekly_hours(self) -> float:
        """The stored schedule spreads the hours evenly over the weeks of the step."""
        return self.hours_planned / self.weeks


@dataclass(frozen=True, slots=True)
class GraphEdge:
    from_key: uuid.UUID
    to_key: uuid.UUID
    reason: EdgeReason


@dataclass(frozen=True, slots=True)
class GraphLink:
    """The step serves the variant, through this outcome when there is one."""

    step_key: uuid.UUID
    variant_id: uuid.UUID
    outcome_id: uuid.UUID | None = None


@dataclass(frozen=True, slots=True)
class PlanGraph:
    steps: tuple[GraphStep, ...] = ()
    edges: tuple[GraphEdge, ...] = ()
    links: tuple[GraphLink, ...] = ()

    def by_key(self) -> dict[uuid.UUID, GraphStep]:
        return {step.key: step for step in self.steps}

    def served_variants(self) -> dict[uuid.UUID, tuple[uuid.UUID, ...]]:
        """Step key to the variants it works for. More than one makes the step a shared node."""
        served: dict[uuid.UUID, set[uuid.UUID]] = defaultdict(set)
        for link in self.links:
            served[link.step_key].add(link.variant_id)
        return {key: tuple(sorted(variants, key=str)) for key, variants in served.items()}

    def descendants(self, keys: frozenset[uuid.UUID]) -> frozenset[uuid.UUID]:
        """The given steps and everything that comes after them."""
        following: dict[uuid.UUID, list[uuid.UUID]] = defaultdict(list)
        for edge in self.edges:
            following[edge.from_key].append(edge.to_key)
        seen, queue = set(keys), list(keys)
        while queue:
            for key in following[queue.pop()]:
                if key not in seen:
                    seen.add(key)
                    queue.append(key)
        return frozenset(seen)

    def week_loads(self, *, since: date) -> dict[date, float]:
        """Hours per week of the steps still to be done, starting from the given week."""
        loads: dict[date, float] = defaultdict(float)
        for step in self.steps:
            if step.finished or step.hours_planned == 0:
                continue
            for week in weeks_between(max(step.week_start, since), step.week_end):
                loads[week] += step.weekly_hours
        return dict(loads)

    def rekeyed(self, mapping: Mapping[uuid.UUID, uuid.UUID]) -> "PlanGraph":
        """The same graph with some step keys replaced, used when new steps get their ids."""

        def new(key: uuid.UUID) -> uuid.UUID:
            return mapping.get(key, key)

        return PlanGraph(
            steps=tuple(replace(step, key=new(step.key)) for step in self.steps),
            edges=tuple(replace(edge, from_key=new(edge.from_key), to_key=new(edge.to_key)) for edge in self.edges),
            links=tuple(replace(link, step_key=new(link.step_key)) for link in self.links),
        )
