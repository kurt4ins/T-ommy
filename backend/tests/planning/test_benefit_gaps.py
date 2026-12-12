"""Why a program got no olympiad route, in words for the person."""

from datetime import date

from tests.planning import world
from tnavigator.modules.planning.domain.benefit_gaps import BenefitGap, BenefitOffer, GapReason, describe
from tnavigator.modules.planning.domain.facts import OpportunityFacts

CLOSED = BenefitOffer("Высшая проба", GapReason.REGISTRATION_CLOSED, date(2026, 9, 22))


def test_program_without_olympiads_in_the_catalog() -> None:
    assert describe([BenefitGap("Компьютерные технологии")], last_grade=False) == (
        "Для «Компьютерные технологии» в каталоге нет олимпиад с льготами при поступлении",
    )


def test_closed_registration_names_the_olympiad_and_its_date() -> None:
    (line,) = describe([BenefitGap("Программная инженерия", (CLOSED,))], last_grade=False)

    assert (
        line
        == "Олимпиады с льготами для «Программная инженерия»: регистрация уже закрыта: «Высшая проба» (до 22.09.2026)"
    )


def test_last_grade_is_told_that_the_next_season_comes_too_late() -> None:
    (line,) = describe([BenefitGap("Программная инженерия", (CLOSED,))], last_grade=True)

    assert "следующий сезон пройдёт уже после поступления" in line


def test_every_reason_is_named_and_long_lists_are_cut() -> None:
    offers = (
        CLOSED,
        *(BenefitOffer(f"Олимпиада {n}", GapReason.NOT_FOR_PERSON) for n in range(5)),
        BenefitOffer("Физтех", GapReason.EXCLUDED),
    )

    (line,) = describe([BenefitGap("ПМИ", offers)], last_grade=False)

    assert "регистрация уже закрыта: «Высшая проба»" in line
    assert "не подходят по условиям" in line
    assert "«Олимпиада 2» и ещё 2" in line
    assert "убраны из маршрута: «Физтех»" in line


def test_olympiad_facts_end_their_work_with_the_olympiad_not_the_registration() -> None:
    olympiad: OpportunityFacts = world.opportunity_facts_of(
        "olymp", "olympiad", deadline=date(2027, 1, 31), starts=date(2027, 1, 15), ends=date(2027, 3, 15)
    )

    assert olympiad.due_on == date(2027, 1, 31)  # what the person must not miss
    assert olympiad.work_end == date(2027, 3, 15)  # how long preparing for it may go on
