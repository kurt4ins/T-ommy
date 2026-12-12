"""Why a goal's programs have no olympiad route: in words the person can act on.

When the strategy "through olympiads" comes out empty, "nothing suitable in the catalog" is not
enough: the person cannot tell whether the catalog has no olympiads for the program at all, or
has them and the registration is over, or the olympiads are for other grades. This module looks
at the olympiads (and other opportunities) whose outcomes give a benefit for each program and
says which of the three it is.
"""

import uuid
from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass
from datetime import date
from enum import StrEnum

from tnavigator.modules.planning.domain.admission import benefit_applies
from tnavigator.modules.planning.domain.facts import BENEFIT_OUTCOMES, OpportunityFacts, Person, ProgramFacts
from tnavigator.modules.planning.domain.requirements import unmet_personal

SHOWN_PER_PROGRAM = 3


class GapReason(StrEnum):
    NONE_IN_CATALOG = "none_in_catalog"
    REGISTRATION_CLOSED = "registration_closed"
    NOT_FOR_PERSON = "not_for_person"
    """Open, but the person does not fit: grade, track, format, money or region."""
    EXCLUDED = "excluded"
    """Taken out of the route on purpose."""
    NOT_PLANNED = "not_planned"
    """Open and fitting, but the route could not include it (its own requirements could not be met)."""


@dataclass(frozen=True, slots=True)
class BenefitOffer:
    title: str
    reason: GapReason
    closed_on: date | None = None


@dataclass(frozen=True, slots=True)
class BenefitGap:
    program_name: str
    offers: tuple[BenefitOffer, ...] = ()
    """Opportunities that give a benefit for the program and why none of them made it into the route."""


def _gives_benefit(opportunity: OpportunityFacts, program: ProgramFacts) -> bool:
    return any(o.type in BENEFIT_OUTCOMES and benefit_applies(o, program.id) for o in opportunity.outcomes)


def _why_not(
    opportunity: OpportunityFacts, person: Person, today: date, capacity: int, excluded: Collection[uuid.UUID]
) -> BenefitOffer:
    due = opportunity.due_on
    if opportunity.id in excluded:
        return BenefitOffer(opportunity.title, GapReason.EXCLUDED)
    if due is not None and due < today:
        return BenefitOffer(opportunity.title, GapReason.REGISTRATION_CLOSED, due)
    if unmet_personal(opportunity, person, capacity=capacity):
        return BenefitOffer(opportunity.title, GapReason.NOT_FOR_PERSON)
    return BenefitOffer(opportunity.title, GapReason.NOT_PLANNED)


def benefit_gaps(
    programs: Iterable[ProgramFacts],
    candidates: Iterable[OpportunityFacts],
    person: Person,
    today: date,
    *,
    capacity: int,
    excluded: Collection[uuid.UUID] = (),
) -> tuple[BenefitGap, ...]:
    """For every program: the opportunities that would give it a benefit, and why each is out of reach."""
    pool = sorted(candidates, key=lambda o: (o.title, str(o.id)))
    return tuple(
        BenefitGap(
            program.name,
            tuple(_why_not(o, person, today, capacity, excluded) for o in pool if _gives_benefit(o, program)),
        )
        for program in programs
    )


def _date(day: date) -> str:
    return day.strftime("%d.%m.%Y")


def _titles(offers: Sequence[BenefitOffer], *, with_dates: bool = False) -> str:
    shown = [f"«{o.title}»" + (f" (до {_date(o.closed_on)})" if with_dates and o.closed_on else "") for o in offers]
    rest = len(offers) - SHOWN_PER_PROGRAM
    return ", ".join(shown[:SHOWN_PER_PROGRAM]) + (f" и ещё {rest}" if rest > 0 else "")


_GROUPS = {
    GapReason.REGISTRATION_CLOSED: "регистрация уже закрыта",
    GapReason.NOT_FOR_PERSON: "не подходят по условиям (класс, формат, регион или цена)",
    GapReason.EXCLUDED: "убраны из маршрута",
    GapReason.NOT_PLANNED: "не удалось встроить в маршрут",
}


def _sentence(gap: BenefitGap, *, last_grade: bool) -> str:
    name = f"«{gap.program_name}»"
    if not gap.offers:
        return f"Для {name} в каталоге нет олимпиад с льготами при поступлении"
    parts = []
    for reason, words in _GROUPS.items():
        offers = [o for o in gap.offers if o.reason is reason]
        if not offers:
            continue
        closed = reason is GapReason.REGISTRATION_CLOSED
        later = ", следующий сезон пройдёт уже после поступления" if closed and last_grade else ""
        parts.append(f"{words}{later}: {_titles(offers, with_dates=closed)}")
    return f"Олимпиады с льготами для {name}: " + "; ".join(parts)


def describe(gaps: Sequence[BenefitGap], *, last_grade: bool) -> tuple[str, ...]:
    """One sentence per program, for the person. ``last_grade``: no next season of olympiads before admission."""
    return tuple(_sentence(gap, last_grade=last_grade) for gap in gaps)
