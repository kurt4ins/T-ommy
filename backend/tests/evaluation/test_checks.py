"""The independent check of a plan: it must catch what a person cannot actually do."""

import uuid
from datetime import date

from evaluation.checks import (
    OpportunityFacts,
    PersonFacts,
    PlannedStep,
    Problem,
    SkillGrant,
    check_plan,
    feasible_share,
    named_skill_gaps,
)

TODAY = date(2026, 9, 1)
MONDAY = date(2026, 9, 7)
PERSON = PersonFacts(track="school", grade=11, hours_per_week=10, paid_prep=False)


def step(
    opportunity: OpportunityFacts | None,
    *,
    status: str = "planned",
    week_start: date = MONDAY,
    week_end: date = MONDAY,
    hours: float = 4,
    kind: str = "catalog",
    opportunity_id: uuid.UUID | None = None,
) -> PlannedStep:
    found = opportunity.id if opportunity else opportunity_id
    title = opportunity.title if opportunity else "Свой шаг"
    return PlannedStep(str(uuid.uuid4()), title, kind, status, found, week_start, week_end, hours)


def facts(title: str = "Курс", **values: object) -> OpportunityFacts:
    return OpportunityFacts(id=uuid.uuid4(), title=title, kind="course", **values)  # type: ignore[arg-type]


def problems(steps: list[PlannedStep], known: list[OpportunityFacts], person: PersonFacts = PERSON) -> list[set[str]]:
    verdicts = check_plan(steps, opportunities={o.id: o for o in known}, person=person, today=TODAY)
    return [{p.value for p in verdict.problems} for verdict in verdicts]


def test_step_within_dates_audience_and_hours_is_feasible() -> None:
    course = facts(audience_track="school", grade_min=10, grade_max=11, deadline_on=date(2026, 10, 1))
    assert problems([step(course)], [course]) == [set()]


def test_step_that_is_not_in_the_catalog_is_not_feasible() -> None:
    invented = step(None, opportunity_id=uuid.uuid4())
    assert problems([invented], []) == [{Problem.UNKNOWN_OPPORTUNITY}]


def test_own_exam_preparation_needs_no_catalog_record() -> None:
    assert problems([step(None, kind="exam_prep")], []) == [set()]


def test_closed_registration_and_late_schedule_are_caught() -> None:
    closed = facts("Закрытый", deadline_on=date(2026, 8, 20))
    late = facts("Поздний", deadline_on=date(2026, 9, 10))
    found = problems(
        [step(closed), step(late, week_start=date(2026, 9, 21), week_end=date(2026, 9, 21))], [closed, late]
    )
    assert Problem.CLOSED in found[0]
    assert found[1] == {Problem.AFTER_DEADLINE}


def test_audience_price_and_format_are_checked_against_the_profile() -> None:
    for_college = facts(audience_track="spo")
    for_ninth = facts(grade_min=8, grade_max=9)
    paid = facts(price=5000)
    offline = facts(format="offline")
    online_person = PersonFacts(track="school", grade=11, hours_per_week=40, paid_prep=False, format="online")
    known = [for_college, for_ninth, paid, offline]
    assert problems([step(o) for o in known], known, online_person) == [
        {Problem.WRONG_TRACK},
        {Problem.WRONG_GRADE},
        {Problem.NOT_FREE},
        {Problem.WRONG_FORMAT},
    ]


def test_opportunity_open_to_anybody_suits_both_tracks() -> None:
    course = facts(audience_track="any")
    assert problems([step(course)], [course]) == [set()]


def test_week_with_more_hours_than_the_person_has_is_an_overload() -> None:
    one, two = facts("Один"), facts("Два")
    assert problems([step(one, hours=6), step(two, hours=6)], [one, two]) == [
        {Problem.WEEK_OVERLOAD},
        {Problem.WEEK_OVERLOAD},
    ]


def test_hours_of_a_long_step_are_spread_over_its_weeks() -> None:
    long = facts("Длинный")
    planned = step(long, week_end=date(2026, 9, 28), hours=40)
    assert problems([planned], [long]) == [set()]


def test_required_skill_must_come_from_the_profile_or_an_earlier_step() -> None:
    basics = facts("Основы", gives_skills=(SkillGrant("python", 2),))
    advanced = facts("Продвинутый", skill_requirements=(SkillGrant("python", 2),))
    later = date(2026, 9, 14)

    assert problems([step(advanced)], [basics, advanced]) == [{Problem.SKILL_MISSING}]
    in_order = [step(basics), step(advanced, week_start=later, week_end=later)]
    assert problems(in_order, [basics, advanced]) == [set(), set()]
    skilled = PersonFacts(track="school", grade=11, hours_per_week=10, paid_prep=False, skills={"python": 3})
    assert problems([step(advanced)], [basics, advanced], skilled) == [set()]


def test_gap_the_plan_names_makes_the_step_conditional_not_infeasible() -> None:
    internship = facts("Стажировка", skill_requirements=(SkillGrant("algorithms", 2), SkillGrant("python", 2)))
    known = {internship.id: internship}

    def verdict(named: dict[str, int]) -> tuple[bool, bool, set[str]]:
        (found,) = check_plan([step(internship)], opportunities=known, person=PERSON, today=TODAY, named_gaps=named)
        return found.feasible, found.conditional, {p.value for p in found.problems}

    assert verdict({"algorithms": 2, "python": 2}) == (False, True, set())
    assert verdict({"algorithms": 2}) == (False, False, {Problem.SKILL_MISSING}), "one gap is kept silent"
    assert verdict({"algorithms": 1, "python": 2}) == (False, False, {Problem.SKILL_MISSING}), "a smaller gap is named"
    assert named_skill_gaps(
        {"uncovered": [{"kind": "skill", "subject": "python", "level": 2}, {"kind": "target", "subject": None}]}
    ) == {"python": 2}


def test_named_gap_does_not_excuse_other_problems() -> None:
    closed = facts("Закрытая", deadline_on=date(2026, 8, 1), skill_requirements=(SkillGrant("python", 2),))
    (found,) = check_plan(
        [step(closed)], opportunities={closed.id: closed}, person=PERSON, today=TODAY, named_gaps={"python": 2}
    )
    assert not found.feasible
    assert not found.conditional


def test_final_stage_needs_the_qualifying_stage_before_it() -> None:
    final = facts("Финал")
    qualifying = facts("Отбор", next_stage_ids=(final.id,))
    later = date(2026, 9, 14)

    assert problems([step(final)], [final, qualifying]) == [{Problem.STAGE_SKIPPED}]
    assert problems(
        [step(qualifying, status="done"), step(final, week_start=later, week_end=later)], [final, qualifying]
    ) == [set()]


def test_finished_steps_are_not_judged_and_do_not_take_hours() -> None:
    closed = facts("Прошедший", deadline_on=date(2026, 8, 1))
    course = facts("Курс")
    verdicts = check_plan(
        [step(closed, status="done", hours=10), step(course, hours=10)],
        opportunities={closed.id: closed, course.id: course},
        person=PERSON,
        today=TODAY,
    )
    assert [v.title for v in verdicts] == ["Курс"]
    assert feasible_share(verdicts) == 1.0


def test_share_of_feasible_steps_of_an_empty_plan_is_unknown() -> None:
    assert feasible_share([]) is None
