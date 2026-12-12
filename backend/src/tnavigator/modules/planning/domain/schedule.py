"""Lays steps out by weeks inside the person's weekly hours.

A step is stored as a span of weeks with a total of hours, spread evenly.
Steps with their own dates (a course) or a kept schedule are placed first;
the rest go in order of priority, each finishing as early as the free hours allow.
"""

import math
import uuid
from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date

from tnavigator.modules.planning.domain.facts import week_of
from tnavigator.modules.planning.domain.graph import WEEK, weeks_between

HORIZON_WEEKS = 104
"""How far ahead a step without any deadline may be planned."""

_EPSILON = 1e-9

type Slot = tuple[date, date]


@dataclass(frozen=True, slots=True)
class WorkItem:
    key: uuid.UUID
    title: str
    hours: int
    priority: int = 0
    due_on: date | None = None
    max_per_week: int | None = None
    not_after: date | None = None
    """Monday of the last week the work may take."""
    fixed: Slot | None = None
    """The step keeps these weeks: it has its own dates or its schedule is preserved."""
    finished: bool = False
    """Takes no time anymore and holds nothing back."""


def _fit(item: WorkItem, earliest: date, latest: date | None, load: dict[date, float], capacity: int) -> Slot | None:
    """Weeks for one step inside the free hours, or ``None`` when there is no room before its last week."""
    if item.hours == 0:
        # A milestone: it sits in the week of its date, after everything it waits for.
        week = max(earliest, week_of(item.due_on)) if item.due_on else earliest
        return week, week
    last = latest if latest is not None else earliest + WEEK * HORIZON_WEEKS
    per_week = min(capacity, item.max_per_week or capacity)
    if last < earliest or per_week <= 0:
        return None
    min_weeks = math.ceil(item.hours / per_week)
    total_weeks = (last - earliest).days // 7 + 1
    # Finish as early as possible, and among such spans take the shortest one.
    for end_index in range(min_weeks - 1, total_weeks):
        for weeks in range(min_weeks, end_index + 2):
            start = earliest + WEEK * (end_index - weeks + 1)
            share = item.hours / weeks
            if all(load[start + WEEK * i] + share <= capacity + _EPSILON for i in range(weeks)):
                return start, start + WEEK * (weeks - 1)
    return None


type _Order = Callable[[WorkItem, date], tuple[object, ...]]
"""Order among the steps ready to be placed. The date is the nearest deadline of the step or of anything after it."""


def _by_deadline(item: WorkItem, urgent_by: date) -> tuple[object, ...]:
    return (urgent_by, -item.priority, item.title, str(item.key))


def _by_priority(item: WorkItem, urgent_by: date) -> tuple[object, ...]:
    return (-item.priority, urgent_by, item.title, str(item.key))


def _urgency(items: Sequence[WorkItem], after: Mapping[uuid.UUID, list[uuid.UUID]]) -> dict[uuid.UUID, date]:
    """The nearest deadline among a step and every step that waits for it.

    A step with no deadline of its own that opens the way to an olympiad is as urgent as the
    olympiad: otherwise a course due in May takes the free hours of December first, and the
    olympiad chain, ready only later, finds no room before its own date.
    """
    due = {item.key: item.due_on or date.max for item in items}
    found: dict[uuid.UUID, date] = {}

    def visit(key: uuid.UUID, trail: frozenset[uuid.UUID]) -> date:
        if key in found:
            return found[key]
        nearest = due[key]
        for follower in after.get(key, ()):
            if follower in due and follower not in trail:
                nearest = min(nearest, visit(follower, trail | {key}))
        found[key] = nearest
        return nearest

    for item in items:
        visit(item.key, frozenset())
    return found


def _place(
    items: Sequence[WorkItem], edges: Iterable[tuple[uuid.UUID, uuid.UUID]], capacity: int, today: date, order: _Order
) -> tuple[dict[uuid.UUID, Slot], bool]:
    this_week = week_of(today)
    by_key = {item.key: item for item in items}
    before: dict[uuid.UUID, list[uuid.UUID]] = defaultdict(list)
    after: dict[uuid.UUID, list[uuid.UUID]] = defaultdict(list)
    for first, then in edges:
        if first in by_key and then in by_key:
            before[then].append(first)
            after[first].append(then)

    load: dict[date, float] = defaultdict(float)
    slots: dict[uuid.UUID, Slot] = {}
    everything_fits = True

    def occupy(item: WorkItem, slot: Slot) -> None:
        slots[item.key] = slot
        if item.finished or item.hours == 0:
            return
        weeks = (slot[1] - slot[0]).days // 7 + 1
        for week in weeks_between(max(slot[0], this_week), slot[1]):
            load[week] += item.hours / weeks

    for item in items:
        if item.fixed is not None or item.finished:
            occupy(item, item.fixed or (this_week, this_week))

    urgency = _urgency(items, after)

    def rank(item: WorkItem) -> tuple[object, ...]:
        return order(item, urgency[item.key])

    waiting = {item.key: len(before[item.key]) for item in items}
    ready = sorted((item for item in items if waiting[item.key] == 0), key=rank)
    while ready:
        item = ready.pop(0)
        if item.key not in slots:
            starts = [slots[k][1] + WEEK for k in before[item.key] if not by_key[k].finished and k in slots]
            ends = [slots[k][0] - WEEK for k in after[item.key] if k in slots and not by_key[k].finished]
            if item.not_after is not None:
                ends.append(item.not_after)
            earliest, latest = max([this_week, *starts]), min(ends, default=None)
            slot = _fit(item, earliest, latest, load, capacity)
            if slot is None:
                # No room: take the whole window and let the validator report the overloaded weeks.
                everything_fits = False
                slot = (earliest, max(earliest, latest or earliest))
            occupy(item, slot)
        for follower in after[item.key]:
            waiting[follower] -= 1
            if waiting[follower] == 0:
                ready.append(by_key[follower])
        ready.sort(key=rank)
    # Steps caught in a cycle never become ready; the validator reports the cycle itself.
    for item in items:
        slots.setdefault(item.key, (this_week, this_week))
    return slots, everything_fits


def schedule(
    items: Sequence[WorkItem], edges: Iterable[tuple[uuid.UUID, uuid.UUID]], *, capacity: int, today: date
) -> dict[uuid.UUID, Slot]:
    """Weeks for every step. ``edges`` are pairs "this one first, then that one".

    While everything fits, steps are placed by deadline: this fits the most. When the hours are
    not enough for everything, steps that serve more variants get their weeks first and the
    overload falls on the rest.
    """
    pairs = list(edges)
    slots, everything_fits = _place(items, pairs, capacity, today, _by_deadline)
    if not everything_fits:
        slots, _ = _place(items, pairs, capacity, today, _by_priority)
    return slots
