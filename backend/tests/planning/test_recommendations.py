"""The verdict on one proposed route for the "feasible recommendations" metric."""

from tnavigator.modules.planning.domain.recommendations import check_recommendation
from tnavigator.modules.planning.domain.values import RecommendationVerdict


def verdict(**counts: int | list[str]) -> RecommendationVerdict:
    arguments = {"steps": 3, "error_codes": [], "unconfirmed_facts": 0, "hours_unknown": 0, "uncovered": 0} | counts
    return check_recommendation(**arguments).verdict  # type: ignore[arg-type]


def test_route_without_errors_and_doubts_is_feasible() -> None:
    assert verdict() is RecommendationVerdict.FEASIBLE


def test_route_with_an_error_of_the_check_is_infeasible_whatever_else_is_known() -> None:
    assert verdict(error_codes=["deadline_in_past"], unconfirmed_facts=2) is RecommendationVerdict.INFEASIBLE


def test_route_the_check_could_not_see_whole_needs_clarification() -> None:
    assert verdict(hours_unknown=1) is RecommendationVerdict.NEEDS_CLARIFICATION
    assert verdict(uncovered=1) is RecommendationVerdict.NEEDS_CLARIFICATION


def test_rules_of_a_future_year_not_confirmed_yet_do_not_lower_the_verdict() -> None:
    assert verdict(unconfirmed_facts=2) is RecommendationVerdict.FEASIBLE


def test_properties_hold_only_codes_and_counts() -> None:
    check = check_recommendation(
        steps=4,
        error_codes=["week_overload", "deadline_in_past", "week_overload"],
        unconfirmed_facts=0,
        hours_unknown=1,
        uncovered=0,
    )

    assert check.properties() == {
        "verdict": "infeasible",
        "feasible": False,
        "error_codes": ["deadline_in_past", "week_overload"],
        "errors_count": 2,
        "steps_count": 4,
        "unconfirmed_facts_count": 0,
        "relies_on_unconfirmed": False,
        "hours_unknown_count": 1,
        "uncovered_count": 0,
    }
