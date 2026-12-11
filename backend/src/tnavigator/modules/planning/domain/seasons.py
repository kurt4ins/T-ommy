"""An olympiad is held every year: when this season's registration is over, the next season is still ahead.

The catalog keeps the dates of the season its sources describe. For a person who will still be
at school next year, an olympiad whose registration has closed is planned for the next season:
the dates are last season's plus a year, and the opportunity is marked so that the plan says the
date is an estimate. When the sources publish the real dates, the catalog's record changes,
the dates are no longer in the past and the mark goes away by itself.

Nothing is moved for a person in the last grade: their admission comes before the next season ends.
"""

import uuid
from collections.abc import Collection, Mapping
from dataclasses import replace
from datetime import date

from tnavigator.modules.planning.domain.facts import OUTCOME_NEXT_STAGE, OpportunityFacts, Person

KIND_OLYMPIAD = "olympiad"
SCHOOL_TRACK = "school"
LAST_GRADE = 11


def a_year_later(day: date) -> date:
    try:
        return day.replace(year=day.year + 1)
    except ValueError:  # 29 February
        return day.replace(year=day.year + 1, day=28)


def _moved(opportunity: OpportunityFacts) -> OpportunityFacts:
    return replace(
        opportunity,
        starts_on=a_year_later(opportunity.starts_on) if opportunity.starts_on else None,
        deadline_on=a_year_later(opportunity.deadline_on) if opportunity.deadline_on else None,
        ends_on=a_year_later(opportunity.ends_on) if opportunity.ends_on else None,
        next_season=True,
    )


def _fits_next_year(opportunity: OpportunityFacts, person: Person) -> bool:
    grade = person.grade + 1
    if person.track != SCHOOL_TRACK or grade > LAST_GRADE:
        return False
    low, high = opportunity.grade_min, opportunity.grade_max
    return (low is None or grade >= low) and (high is None or grade <= high)


def with_next_season(
    opportunities: Mapping[uuid.UUID, OpportunityFacts],
    person: Person,
    today: date,
    *,
    taken: Collection[uuid.UUID] = (),
) -> dict[uuid.UUID, OpportunityFacts]:
    """The same facts, with the olympiads the person has missed this season moved to the next one.

    ``taken`` are the opportunities the person already has a step or a result in: those belong
    to the season they happened in and stay as they are. A stage that follows a moved one moves
    with it, otherwise the final would come before its own qualifying round.
    """

    def movable(opportunity: OpportunityFacts) -> bool:
        return (
            opportunity.kind == KIND_OLYMPIAD
            and opportunity.id not in taken
            and not opportunity.next_season
            and _fits_next_year(opportunity, person)
        )

    moved = {o.id for o in opportunities.values() if movable(o) and o.due_on is not None and o.due_on < today}
    queue = list(moved)
    while queue:
        for outcome in opportunities[queue.pop()].outcomes:
            following = opportunities.get(outcome.next_opportunity_id) if outcome.next_opportunity_id else None
            if outcome.type != OUTCOME_NEXT_STAGE or following is None:
                continue
            if following.id not in moved and movable(following):
                moved.add(following.id)
                queue.append(following.id)
    return {i: _moved(o) if i in moved else o for i, o in opportunities.items()}
