"""Whether the goal's own opportunity can be taken at all, and the words that say why not."""

from dataclasses import replace
from datetime import date
from typing import Any

from tests.planning.world import TODAY, answers, opportunity_facts_of, requirement
from tnavigator.modules.planning.application.facts import person_facts
from tnavigator.modules.planning.domain.facts import Person
from tnavigator.modules.planning.domain.reachability import target_problems
from tnavigator.modules.planning.domain.requirements import unmet_personal


def person(**kwargs: Any) -> Person:
    return person_facts(answers(**kwargs), skill_levels={}, scores=[], achievements=[])


def test_an_internship_in_another_region_names_the_region_and_the_profile_answer() -> None:
    kontur = opportunity_facts_of(
        "kontur",
        "internship",
        track="spo",
        requirements=(requirement("region", value={"regions": ["Свердловская область"]}),),
    )

    problems = target_problems(kontur, person(track="spo", grade=4, region="Москва"), today=TODAY)

    assert problems == [
        "она только для региона Свердловская область, а в профиле у тебя Москва, и переезд ты не рассматриваешь"
    ]


def test_skills_are_not_a_problem_of_the_target_because_steps_give_them() -> None:
    internship = opportunity_facts_of(
        "internship", "internship", track="spo", requirements=(requirement("skill", skill="git", level=1),)
    )

    assert target_problems(internship, person(track="spo", grade=3), today=TODAY) == []


def test_track_grade_and_a_closed_application_are_named() -> None:
    for_students = opportunity_facts_of("for_students", "internship", track="spo", grades=(2, 4))
    closed = opportunity_facts_of("closed", "internship", deadline=date(2026, 1, 10))

    assert target_problems(for_students, person(track="school", grade=10), today=TODAY)[0] == (
        "она для студентов колледжей"
    )
    assert target_problems(for_students, person(track="spo", grade=1), today=TODAY) == ["она для 2–4 курса, а у тебя 1"]
    assert target_problems(closed, person(), today=TODAY) == ["приём заявок закончился 10.01.2026"]


def test_a_person_ready_to_move_can_go_for_an_internship_in_another_region() -> None:
    kontur = opportunity_facts_of(
        "kontur",
        "internship",
        track="spo",
        requirements=(requirement("region", value={"regions": ["Свердловская область"]}),),
    )
    moving = replace(person(track="spo", grade=4, region="Москва"), ready_to_relocate=True)

    assert target_problems(kontur, moving, today=TODAY) == []


def test_moving_does_not_open_an_olympiad_for_the_residents_of_another_region() -> None:
    regional = opportunity_facts_of(
        "regional", "olympiad", requirements=(requirement("region", value={"regions": ["Свердловская область"]}),)
    )
    moving = replace(person(region="Москва"), ready_to_relocate=True)

    assert unmet_personal(regional, moving, capacity=10) != []
