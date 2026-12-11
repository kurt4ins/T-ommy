"""An olympiad whose registration is over is planned for the next season, when the person is still at school then."""

import uuid
from datetime import date

from tnavigator.modules.planning.domain.facts import OUTCOME_NEXT_STAGE, OpportunityFacts, OutcomeFacts, Person
from tnavigator.modules.planning.domain.requirements import unmet_personal
from tnavigator.modules.planning.domain.seasons import a_year_later, with_next_season

TODAY = date(2026, 12, 11)
ORGANIZATION = uuid.uuid4()


def olympiad(title: str = "Олимпиада", **changes: object) -> OpportunityFacts:
    facts: dict[str, object] = {
        "id": uuid.uuid4(),
        "organization_id": ORGANIZATION,
        "kind": "olympiad",
        "title": title,
        "audience_track": "school",
        "grade_min": 7,
        "grade_max": 11,
        "starts_on": date(2026, 9, 25),
        "deadline_on": date(2026, 9, 22),
        "ends_on": date(2027, 2, 15),
    }
    return OpportunityFacts(**(facts | changes))  # type: ignore[arg-type]


def schoolchild(grade: int, track: str = "school") -> Person:
    return Person(track=track, grade=grade, region="Москва", hours_per_week=8)


def moved(opportunity: OpportunityFacts, person: Person, **kwargs: object) -> OpportunityFacts:
    return with_next_season({opportunity.id: opportunity}, person, TODAY, **kwargs)[opportunity.id]  # type: ignore[arg-type]


def test_missed_olympiad_moves_a_year_ahead_for_a_tenth_grader() -> None:
    result = moved(olympiad(), schoolchild(10))

    assert result.next_season
    assert (result.starts_on, result.deadline_on, result.ends_on) == (
        date(2027, 9, 25),
        date(2027, 9, 22),
        date(2028, 2, 15),
    )


def test_nothing_moves_in_the_last_grade_or_outside_school() -> None:
    assert not moved(olympiad(), schoolchild(11)).next_season
    assert not moved(olympiad(), schoolchild(2, track="spo")).next_season


def test_olympiad_the_person_outgrows_by_next_year_does_not_move() -> None:
    assert not moved(olympiad(grade_max=9), schoolchild(9)).next_season


def test_olympiad_still_open_and_other_kinds_stay_as_they_are() -> None:
    open_one = olympiad(deadline_on=date(2027, 1, 20))
    course = olympiad(kind="course")

    assert moved(open_one, schoolchild(10)) == open_one
    assert moved(course, schoolchild(10)) == course


def test_olympiad_the_person_already_took_part_in_stays_in_its_season() -> None:
    taken = olympiad()

    assert moved(taken, schoolchild(10), taken={taken.id}) == taken


def test_final_moves_together_with_its_qualifying_round() -> None:
    final = olympiad("Финал", starts_on=date(2027, 2, 1), deadline_on=None, ends_on=date(2027, 2, 15))
    invites = OutcomeFacts(id=uuid.uuid4(), type=OUTCOME_NEXT_STAGE, next_opportunity_id=final.id)
    qualifying = olympiad("Отбор", ends_on=date(2026, 11, 20), outcomes=(invites,))

    result = with_next_season({final.id: final, qualifying.id: qualifying}, schoolchild(10), TODAY)

    assert result[qualifying.id].next_season
    assert result[final.id].next_season
    assert result[final.id].ends_on == date(2028, 2, 15)


def test_grade_is_checked_as_of_next_year() -> None:
    eighth_and_up = moved(olympiad(grade_min=8), schoolchild(7))

    assert eighth_and_up.next_season
    assert unmet_personal(eighth_and_up, schoolchild(7), capacity=8) == []


def test_29_february_becomes_28() -> None:
    assert a_year_later(date(2028, 2, 29)) == date(2029, 2, 28)
