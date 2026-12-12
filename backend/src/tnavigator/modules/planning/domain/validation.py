"""Checks a plan with plain code and returns machine-readable errors for the agent to fix.

A plan that does not pass is never shown to the person as a result.
"""

import uuid
from collections import defaultdict
from collections.abc import Collection, Mapping
from dataclasses import dataclass, field
from datetime import date
from enum import StrEnum
from typing import Any

from tnavigator.modules.planning.domain.facts import (
    OUTCOME_NEXT_STAGE,
    OUTCOME_SKILL,
    STATUS_PUBLISHED,
    OpportunityFacts,
    Person,
    week_of,
)
from tnavigator.modules.planning.domain.graph import GraphStep, PlanGraph
from tnavigator.modules.planning.domain.requirements import result_prerequisites, skill_gaps, unmet_personal
from tnavigator.modules.planning.domain.values import DEAD_STEP_STATUSES, SkipReason, StepStatus, Strategy

_EPSILON = 1e-9


class PlanErrorCode(StrEnum):
    DEADLINE_IN_PAST = "deadline_in_past"
    DEADLINE_CHANGED = "deadline_changed"
    UNMET_REQUIREMENT = "unmet_requirement"
    WEEK_OVERLOAD = "week_overload"
    UNKNOWN_OPPORTUNITY = "unknown_opportunity"
    OPPORTUNITY_UNAVAILABLE = "opportunity_unavailable"
    WRONG_ORDER = "wrong_order"
    OUTSIDE_DATES = "outside_dates"
    CYCLE = "cycle"


OVERLOAD_OPTIONS = ("remove_variant", "replace_step", "add_hours")
"""What the person can choose when the plan does not fit into their hours."""


@dataclass(frozen=True, slots=True)
class PlanError:
    code: PlanErrorCode
    message: str
    step_key: uuid.UUID | None = None
    details: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class SkippedStrategy:
    """A strategy that was not proposed, with the errors when its plan did not pass the check."""

    strategy: Strategy
    reason: SkipReason
    errors: tuple[PlanError, ...] = ()
    detail: str | None = None
    """A more exact reason, when the planner knows it: for example, that the olympiads' registration is over."""

    @property
    def message(self) -> str:
        """Why the route is not shown, in words for the person."""
        return self.detail or _SKIP_MESSAGES[self.reason]


_SKIP_MESSAGES = {
    SkipReason.EMPTY: "В каталоге сейчас нет подходящих и открытых шагов для этого пути",
    SkipReason.DUPLICATE: "Этот путь совпадает с другим маршрутом из списка",
    SkipReason.INVALID: "Маршрут не проходит проверку: причины перечислены в ошибках",
}


class _Validator:
    def __init__(
        self,
        graph: PlanGraph,
        opportunities: Mapping[uuid.UUID, OpportunityFacts],
        person: Person,
        today: date,
        capacity: int,
        *,
        open_gaps: frozenset[tuple[uuid.UUID, str]] = frozenset(),
    ) -> None:
        self.open_gaps = open_gaps
        self.graph = graph
        self.opportunities = opportunities
        self.person = person
        self.today = today
        self.capacity = capacity
        self.steps = graph.by_key()
        self.errors: list[PlanError] = []
        self.before: dict[uuid.UUID, list[GraphStep]] = defaultdict(list)
        for edge in graph.edges:
            first = self.steps.get(edge.from_key)
            if first is not None and first.status not in DEAD_STEP_STATUSES:
                self.before[edge.to_key].append(first)

    def _add(self, code: PlanErrorCode, message: str, step: GraphStep | None = None, **details: Any) -> None:
        self.errors.append(PlanError(code, message, step.key if step else None, details))

    def run(self) -> list[PlanError]:
        for step in self.graph.steps:
            if not step.finished:
                self._check_step(step)
        self._check_order()
        self._check_cycles()
        self._check_weeks()
        return self.errors

    def _check_step(self, step: GraphStep) -> None:
        if step.deadline_on is not None and step.deadline_on < self.today:
            self._add(
                PlanErrorCode.DEADLINE_IN_PAST,
                f"Срок шага «{step.title}» уже прошёл: {step.deadline_on.isoformat()}",
                step,
                deadline_on=step.deadline_on.isoformat(),
            )
        if step.opportunity_id is None:
            return
        opportunity = self.opportunities.get(step.opportunity_id)
        if opportunity is None:
            self._add(
                PlanErrorCode.UNKNOWN_OPPORTUNITY,
                f"Шаг «{step.title}» ссылается на возможность, которой нет в каталоге",
                step,
                opportunity_id=str(step.opportunity_id),
            )
            return
        if opportunity.status != STATUS_PUBLISHED:
            self._add(
                PlanErrorCode.OPPORTUNITY_UNAVAILABLE,
                f"Возможность «{opportunity.title}» больше не опубликована",
                step,
                status=opportunity.status,
            )
        self._check_dates(step, opportunity)
        self._check_requirements(step, opportunity)

    def _check_dates(self, step: GraphStep, opportunity: OpportunityFacts) -> None:
        if step.deadline_on != opportunity.due_on:
            self._add(
                PlanErrorCode.DEADLINE_CHANGED,
                f"Срок шага «{step.title}» в плане не совпадает с каталогом",
                step,
                plan=step.deadline_on.isoformat() if step.deadline_on else None,
                catalog=opportunity.due_on.isoformat() if opportunity.due_on else None,
            )
        closes_on = opportunity.work_end if step.status is StepStatus.IN_PROGRESS else opportunity.due_on
        in_plan = step.deadline_on is not None and step.deadline_on < self.today
        if closes_on is not None and closes_on < self.today and not in_plan:
            self._add(
                PlanErrorCode.DEADLINE_IN_PAST,
                f"Срок возможности «{opportunity.title}» уже прошёл: {closes_on.isoformat()}",
                step,
                deadline_on=closes_on.isoformat(),
            )
        last_day = opportunity.work_end
        too_late = last_day is not None and step.week_end > week_of(last_day)
        too_early = (
            opportunity.has_timetable
            and opportunity.starts_on is not None
            and step.week_start < week_of(opportunity.starts_on)
        )
        if too_late or too_early:
            self._add(
                PlanErrorCode.OUTSIDE_DATES,
                f"Шаг «{step.title}» запланирован вне дат возможности",
                step,
                week_start=step.week_start.isoformat(),
                week_end=step.week_end.isoformat(),
                starts_on=opportunity.starts_on.isoformat() if opportunity.starts_on else None,
                ends_on=last_day.isoformat() if last_day else None,
            )

    def _gives_skill(self, step: GraphStep, code: str, level: int) -> bool:
        opportunity = self.opportunities.get(step.opportunity_id) if step.opportunity_id else None
        return opportunity is not None and any(
            o.type == OUTCOME_SKILL and o.skill_code == code and (o.level or 0) >= level and o.given_on_completion()
            for o in opportunity.outcomes
        )

    def _check_requirements(self, step: GraphStep, opportunity: OpportunityFacts) -> None:
        def unmet(requirement: str, **details: Any) -> None:
            self._add(
                PlanErrorCode.UNMET_REQUIREMENT,
                f"Для шага «{step.title}» не выполнено требование: {requirement}",
                step,
                requirement=requirement,
                **details,
            )

        for problem in unmet_personal(opportunity, self.person, capacity=self.capacity):
            unmet(problem.type, **problem.detail)
        earlier = self.before[step.key]
        for gap in skill_gaps(opportunity, self.person):
            code, level = gap.skill_code or "", gap.min_level or 0
            if (opportunity.id, code) in self.open_gaps:
                continue
            if not any(self._gives_skill(s, code, level) for s in earlier):
                unmet("skill", skill_code=code, min_level=level, actual=self.person.skill(code))
        earlier_opportunities = {s.opportunity_id for s in earlier}
        for needed in result_prerequisites(opportunity, self.person):
            if needed.opportunity_id not in earlier_opportunities:
                unmet("result", opportunity_id=str(needed.opportunity_id), condition=needed.condition)
        stages = [
            (candidate, outcome)
            for candidate in self.opportunities.values()
            for outcome in candidate.outcomes
            if outcome.type == OUTCOME_NEXT_STAGE and outcome.next_opportunity_id == opportunity.id
        ]
        passed = any(
            (result := self.person.best_result(candidate.id)) is not None and outcome.earned_by(result)
            for candidate, outcome in stages
        )
        if stages and not passed and not any(c.id in earlier_opportunities for c, _ in stages):
            unmet("next_stage", opportunity_ids=sorted(str(c.id) for c, _ in stages))

    def _check_order(self) -> None:
        for edge in self.graph.edges:
            first, then = self.steps.get(edge.from_key), self.steps.get(edge.to_key)
            if first is None or then is None or first.finished or then.finished:
                continue
            if first.week_end >= then.week_start:
                self._add(
                    PlanErrorCode.WRONG_ORDER,
                    f"Шаг «{first.title}» должен закончиться до начала шага «{then.title}»",
                    then,
                    after_step=str(first.key),
                    reason=edge.reason.value,
                )

    def _check_cycles(self) -> None:
        following: dict[uuid.UUID, list[uuid.UUID]] = defaultdict(list)
        waiting: dict[uuid.UUID, int] = dict.fromkeys(self.steps, 0)
        for edge in self.graph.edges:
            if edge.from_key in self.steps and edge.to_key in self.steps:
                following[edge.from_key].append(edge.to_key)
                waiting[edge.to_key] += 1
        ready = [key for key, count in waiting.items() if count == 0]
        while ready:
            for key in following[ready.pop()]:
                waiting[key] -= 1
                if waiting[key] == 0:
                    ready.append(key)
        stuck = sorted(str(key) for key, count in waiting.items() if count > 0)
        if stuck:
            self._add(PlanErrorCode.CYCLE, "Шаги зависят друг от друга по кругу", None, step_keys=stuck)

    def _check_weeks(self) -> None:
        since = week_of(self.today)
        loads = self.graph.week_loads(since=since)
        for week in sorted(loads):
            hours = loads[week]
            if hours <= self.capacity + _EPSILON:
                continue
            busy = [
                s
                for s in self.graph.steps
                if not s.finished and s.hours_planned > 0 and s.week_start <= week <= s.week_end
            ]
            self._add(
                PlanErrorCode.WEEK_OVERLOAD,
                f"Неделя с {week.isoformat()}: {hours:.1f} ч при запасе {self.capacity} ч",
                None,
                week_start=week.isoformat(),
                hours=round(hours, 1),
                capacity=self.capacity,
                step_keys=[str(s.key) for s in sorted(busy, key=lambda s: (s.priority, s.title))],
                options=list(OVERLOAD_OPTIONS),
            )


def validate_plan(
    graph: PlanGraph,
    *,
    opportunities: Mapping[uuid.UUID, OpportunityFacts],
    person: Person,
    today: date,
    hours_per_week: int,
    open_gaps: Collection[tuple[uuid.UUID, str]] = (),
) -> list[PlanError]:
    """Everything wrong with the plan: deadlines, requirements, order of steps, weekly load.

    ``open_gaps`` are (opportunity, skill code) pairs the plan itself reports as not covered by
    the catalog: the person sees them next to the plan, so they are not errors of the plan.

    ``person`` should already include the plan's finished steps (see ``with_finished_steps``).
    Finished steps themselves are not checked: what is done stays done.
    """
    return _Validator(graph, opportunities, person, today, hours_per_week, open_gaps=frozenset(open_gaps)).run()
