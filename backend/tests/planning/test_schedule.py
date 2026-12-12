"""Laying steps out by weeks inside the person's weekly hours."""

import uuid
from datetime import date, timedelta

from tests.planning.world import uid
from tnavigator.modules.planning.domain.schedule import WorkItem, schedule

MONDAY = date(2026, 12, 14)
WEEK = timedelta(days=7)


def week(number: int) -> date:
    return MONDAY + WEEK * number


def item(name: str, hours: int, **kwargs: object) -> WorkItem:
    return WorkItem(key=uid(name), title=name, hours=hours, **kwargs)  # type: ignore[arg-type]


def plan(
    items: list[WorkItem], edges: list[tuple[str, str]] | None = None, capacity: int = 10
) -> dict[str, tuple[date, date]]:
    pairs = [(uid(a), uid(b)) for a, b in edges or []]
    slots = schedule(items, pairs, capacity=capacity, today=MONDAY + timedelta(days=2))
    names: dict[uuid.UUID, str] = {i.key: i.title for i in items}
    return {names[key]: slot for key, slot in slots.items()}


def test_step_takes_as_few_weeks_as_the_weekly_hours_allow() -> None:
    assert plan([item("a", 25)]) == {"a": (week(0), week(2))}


def test_step_starts_in_the_current_week() -> None:
    assert plan([item("a", 4)])["a"] == (week(0), week(0))


def test_steps_do_not_overload_a_week() -> None:
    slots = plan([item("a", 10, due_on=week(8)), item("b", 10, due_on=week(9))])

    assert slots == {"a": (week(0), week(0)), "b": (week(1), week(1))}


def test_small_steps_share_a_week() -> None:
    slots = plan([item("a", 4), item("b", 6)])

    assert slots == {"a": (week(0), week(0)), "b": (week(0), week(0))}


def test_step_respects_its_own_weekly_limit() -> None:
    assert plan([item("a", 12, max_per_week=3)])["a"] == (week(0), week(3))


def test_step_comes_after_the_step_it_depends_on() -> None:
    slots = plan([item("then", 2), item("first", 2)], edges=[("first", "then")])

    assert slots == {"first": (week(0), week(0)), "then": (week(1), week(1))}


def test_nearest_deadline_goes_first_while_everything_fits() -> None:
    slots = plan([item("shared", 10, priority=40, due_on=week(10)), item("urgent", 10, priority=10, due_on=week(0))])

    assert slots == {"urgent": (week(0), week(0)), "shared": (week(1), week(1))}


def test_step_that_opens_the_way_to_an_urgent_one_is_as_urgent() -> None:
    # The course has no deadline of its own but the olympiad after it does; the essay is due much later.
    slots = plan(
        [
            item("course", 10),
            item("olympiad", 10, due_on=week(1) + timedelta(days=4), not_after=week(1)),
            item("essay", 10, due_on=week(10)),
        ],
        edges=[("course", "olympiad")],
    )

    assert slots["course"] == (week(0), week(0))
    assert slots["olympiad"] == (week(1), week(1))
    assert slots["essay"] == (week(2), week(2))


def test_higher_priority_gets_the_hours_when_there_is_not_enough_for_everything() -> None:
    last_week = week(1)
    slots = plan(
        [
            item("a_single", 20, priority=10, due_on=week(1), not_after=last_week),
            item("b_shared", 20, priority=40, due_on=week(1) + timedelta(days=1), not_after=last_week),
        ]
    )

    # Both need the same two weeks. The shared step keeps them; the other one is laid over it.
    assert slots["b_shared"] == (week(0), week(1))
    assert slots["a_single"] == (week(0), week(1))


def test_step_that_cannot_fit_takes_its_whole_window() -> None:
    assert plan([item("a", 50, not_after=week(2))])["a"] == (week(0), week(2))


def test_fixed_weeks_are_kept_and_take_their_hours() -> None:
    slots = plan([item("course", 20, fixed=(week(0), week(1))), item("prep", 10)])

    assert slots == {"course": (week(0), week(1)), "prep": (week(2), week(2))}


def test_step_before_a_fixed_one_ends_before_it_starts() -> None:
    slots = plan(
        [item("course", 5, fixed=(week(2), week(2))), item("prep", 25)],
        edges=[("prep", "course")],
    )

    # 25 hours do not fit into the two weeks before the course: the overload is left for the validator.
    assert slots["prep"] == (week(0), week(1))


def test_milestone_sits_in_the_week_of_its_date() -> None:
    assert plan([item("apply", 0, due_on=week(5) + timedelta(days=1))])["apply"] == (week(5), week(5))


def test_milestone_waits_for_the_steps_before_it() -> None:
    slots = plan([item("apply", 0, due_on=week(0)), item("course", 20)], edges=[("course", "apply")])

    assert slots["apply"] == (week(2), week(2))


def test_finished_step_keeps_its_weeks_and_takes_no_hours() -> None:
    past = (week(-4), week(-3))
    slots = plan([item("done", 30, fixed=past, finished=True), item("next", 10)], edges=[("done", "next")])

    assert slots == {"done": past, "next": (week(0), week(0))}


def test_steps_in_a_cycle_still_get_weeks() -> None:
    slots = plan([item("a", 2), item("b", 2)], edges=[("a", "b"), ("b", "a")])

    assert set(slots) == {"a", "b"}
