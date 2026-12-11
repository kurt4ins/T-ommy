"""The five metrics of the specification, computed from the records of a run. Plain arithmetic, no database."""

import statistics
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field

from evaluation.runner import NOT_TOUCHED, BuildRecord, EventRecord, RunResult


@dataclass(frozen=True, slots=True)
class Share:
    """A share that remembers what it is a share of. Empty when there was nothing to count."""

    hit: int
    total: int

    @property
    def value(self) -> float | None:
        return self.hit / self.total if self.total else None

    def __str__(self) -> str:
        if not self.total:
            return "нет данных"
        return f"{self.hit / self.total:.0%} ({self.hit} из {self.total})"

    def __add__(self, other: "Share") -> "Share":
        return Share(self.hit + other.hit, self.total + other.total)


@dataclass(frozen=True, slots=True)
class EventSummary:
    event_id: str
    source: str
    affected: int
    """People whose plan the event touched."""
    outcomes: dict[str, int]
    success: Share
    preserved: Share


@dataclass(frozen=True, slots=True)
class BuildSummary:
    people_with_route: int
    people_without_route: tuple[str, ...]
    build_errors: tuple[str, ...]
    routes_shown: int
    routes_not_shown: dict[str, int]
    """Reasons the service gave for not showing a route: ``strategy:reason``."""
    feasible: Share
    """Metric 1. Steps of the shown routes that pass the independent check."""
    conditional: Share
    """Steps that lack only a skill the route itself names as a gap. Not counted in metric 1."""
    infeasible: Share
    problems: dict[str, int]
    routes_failing_own_validator: int
    conditional_routes: int
    routes_with_unknown_hours: int
    reuse_mean: float | None
    """Metric 4. Mean share of shared steps over the shown routes of goals with several variants."""
    reuse_routes: int
    seconds_median: float | None
    """Metric 5, the machine part: from registration to the answer with routes."""
    seconds_max: float | None
    requests_median: float | None


@dataclass(frozen=True, slots=True)
class Summary:
    mode: str
    people: int
    build: BuildSummary
    replan_success: Share
    """Metric 2. Events after which the person has a correct plan and keeps everything done."""
    preserved_progress: Share
    """Metric 3. Finished steps that are still in the plan after the event."""
    useful_progress: Share
    """Finished steps that are still in the plan and still serve a variant of the goal."""
    steps_after_events: Share
    """Open steps of the plans after events that pass the independent check."""
    conditional_after_events: Share
    overload_choices: int
    """Rebuilds where the plan stopped fitting the week and the person got a lighter version with a choice."""
    event_problems: dict[str, int]
    by_source: dict[str, Share]
    by_event: tuple[EventSummary, ...]
    not_applicable: int
    outcomes: dict[str, int] = field(default_factory=dict)


def _merge(counters: Iterable[dict[str, int]]) -> dict[str, int]:
    merged: Counter[str] = Counter()
    for counter in counters:
        merged.update(counter)
    return dict(sorted(merged.items()))


def summarize_builds(builds: Sequence[BuildRecord]) -> BuildSummary:
    shown = [version for build in builds for version in build.versions]
    reusable = [version.shared_step_share for build in builds if build.variants > 1 for version in build.versions]
    timed = [build for build in builds if build.versions]
    return BuildSummary(
        people_with_route=sum(1 for build in builds if build.versions),
        people_without_route=tuple(b.person_id for b in builds if not b.versions and b.error is None),
        build_errors=tuple(f"{b.person_id}: {b.error}" for b in builds if b.error is not None),
        routes_shown=len(shown),
        routes_not_shown=dict(
            sorted(Counter(f"{strategy}:{reason}" for b in builds for strategy, reason in b.skipped).items())
        ),
        feasible=Share(sum(v.feasible_steps for v in shown), sum(v.open_steps for v in shown)),
        conditional=Share(sum(v.conditional_steps for v in shown), sum(v.open_steps for v in shown)),
        infeasible=Share(
            sum(v.open_steps - v.feasible_steps - v.conditional_steps for v in shown), sum(v.open_steps for v in shown)
        ),
        problems=_merge(v.problems for v in shown),
        routes_failing_own_validator=sum(1 for v in shown if v.validator_errors),
        conditional_routes=sum(1 for v in shown if v.feasibility == "conditional"),
        routes_with_unknown_hours=sum(1 for v in shown if v.hours_unknown),
        reuse_mean=round(statistics.fmean(reusable), 3) if reusable else None,
        reuse_routes=len(reusable),
        seconds_median=round(statistics.median(b.seconds_to_first_plan for b in timed), 3) if timed else None,
        seconds_max=round(max(b.seconds_to_first_plan for b in timed), 3) if timed else None,
        requests_median=statistics.median(b.requests for b in timed) if timed else None,
    )


def _success(records: Sequence[EventRecord]) -> Share:
    return Share(sum(r.success for r in records), len(records))


def _preserved(records: Sequence[EventRecord]) -> Share:
    return Share(sum(r.done_kept for r in records), sum(r.done_before for r in records))


def summarize(run: RunResult) -> Summary:
    played = [r for r in run.events if r.applicable]
    by_event = []
    for event_id in dict.fromkeys(r.event_id for r in run.events):
        records = [r for r in played if r.event_id == event_id]
        source = next(r.source for r in run.events if r.event_id == event_id)
        by_event.append(
            EventSummary(
                event_id=event_id,
                source=source,
                affected=len(records),
                outcomes=dict(sorted(Counter(r.outcome for r in records).items())),
                success=_success(records),
                preserved=_preserved(records),
            )
        )
    return Summary(
        mode=run.mode.value,
        people=run.people,
        build=summarize_builds(run.builds),
        replan_success=_success(played),
        preserved_progress=_preserved(played),
        useful_progress=Share(sum(r.done_useful for r in played), sum(r.done_before for r in played)),
        steps_after_events=Share(sum(r.feasible_steps for r in played), sum(r.open_steps for r in played)),
        conditional_after_events=Share(sum(r.conditional_steps for r in played), sum(r.open_steps for r in played)),
        overload_choices=sum(r.overload_choice for r in played),
        event_problems=_merge(r.problems for r in played),
        by_source={
            source: _success([r for r in played if r.source == source])
            for source in dict.fromkeys(r.source for r in played)
        },
        by_event=tuple(by_event),
        not_applicable=sum(1 for r in run.events if not r.applicable),
        outcomes=dict(sorted(Counter(r.outcome for r in played if r.outcome != NOT_TOUCHED).items())),
    )
