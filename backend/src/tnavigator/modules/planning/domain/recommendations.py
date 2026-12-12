"""What the check by code says about one proposed route, in the terms of the "feasible recommendations" metric.

The route is the recommendation. The check is the same one that decides whether a route may be shown:
``infeasible`` routes are never shown, the other two are. The verdict is sent to product analytics
(see ``docs/analytics.md``), so it holds only codes and counts.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from tnavigator.modules.planning.domain.values import RecommendationVerdict


@dataclass(frozen=True, slots=True)
class RecommendationCheck:
    verdict: RecommendationVerdict
    error_codes: tuple[str, ...]
    """Distinct codes of the check's errors, sorted. Empty unless the route is infeasible."""
    steps: int
    unconfirmed_facts: int
    """Facts the route relies on that are not confirmed for the current year yet."""
    hours_unknown: int
    """Steps whose load is not known from the catalog."""
    uncovered: int
    """Needs of the goal that no suitable opportunity covers."""

    def properties(self) -> dict[str, Any]:
        return {
            "verdict": self.verdict.value,
            "feasible": self.verdict is RecommendationVerdict.FEASIBLE,
            "error_codes": list(self.error_codes),
            "errors_count": len(self.error_codes),
            "steps_count": self.steps,
            "unconfirmed_facts_count": self.unconfirmed_facts,
            "relies_on_unconfirmed": self.unconfirmed_facts > 0,
            "hours_unknown_count": self.hours_unknown,
            "uncovered_count": self.uncovered,
        }


def check_recommendation(
    *, steps: int, error_codes: Iterable[str], unconfirmed_facts: int, hours_unknown: int, uncovered: int
) -> RecommendationCheck:
    """``infeasible`` when the check found errors; ``needs_clarification`` when the route passes but the check
    could not see all of it: the load of a step is unknown, or a need of the goal has no step at all;
    ``feasible`` otherwise.

    Rules of a future admission year that are not confirmed yet do not lower the verdict: a school student
    plans a year or two ahead, so almost every route leans on last year's rules, and that is how the
    admission works, not a flaw of the route. They are counted in ``unconfirmed_facts`` all the same.
    """
    codes = tuple(sorted(set(error_codes)))
    if codes:
        verdict = RecommendationVerdict.INFEASIBLE
    elif hours_unknown or uncovered:
        verdict = RecommendationVerdict.NEEDS_CLARIFICATION
    else:
        verdict = RecommendationVerdict.FEASIBLE
    return RecommendationCheck(verdict, codes, steps, unconfirmed_facts, hours_unknown, uncovered)
