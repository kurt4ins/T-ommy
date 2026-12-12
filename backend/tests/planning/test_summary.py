"""The line a proposed route is stored with when the assistant wrote none."""

from tnavigator.modules.planning.application.plans import _summary
from tnavigator.modules.planning.domain.values import Strategy


def test_route_whose_step_hours_are_all_unknown_says_so_instead_of_zero_hours() -> None:
    metrics = {"steps_total": 3, "hours_per_week": 0, "hours_unknown": ["a", "b", "c"], "shared_step_share": 1.0}

    assert _summary(Strategy.EXAMS, metrics, variants=3) == (
        "Через экзамены: шагов 3, часы на них пока не оценены, общих шагов 100%"
    )


def test_route_with_known_hours_gives_the_hours() -> None:
    metrics = {"steps_total": 3, "hours_per_week": 5.6, "hours_unknown": ["a"], "shared_step_share": 0.0}

    assert _summary(Strategy.EXAMS, metrics, variants=1) == "Через экзамены: шагов 3, до 5.6 ч в неделю"
