"""Admission numbers for the programs of the goal, and "what if" scenarios. Reads only."""

import uuid
from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from tnavigator.modules.catalog import interface as catalog
from tnavigator.modules.planning.application import clock
from tnavigator.modules.planning.application.context import load_person, load_programs, step_result
from tnavigator.modules.planning.application.facts import opportunity_facts
from tnavigator.modules.planning.domain.admission import (
    KnownScore,
    VariantAdmission,
    WhatIf,
    admission_year,
    calculate_admission,
    effective_scores,
    what_if,
)
from tnavigator.modules.planning.domain.errors import GoalNotFoundError
from tnavigator.modules.planning.domain.facts import (
    FUNDING_BUDGET,
    FUNDING_PAID,
    AchievementFact,
    OutcomeFacts,
    ProgramFacts,
    earned_outcomes,
    score_key,
    with_finished_steps,
)
from tnavigator.modules.planning.domain.values import StepStatus
from tnavigator.modules.planning.infrastructure import repository
from tnavigator.modules.planning.infrastructure.models import GoalVariantModel


@dataclass(frozen=True, slots=True)
class _Inputs:
    variants: list[tuple[GoalVariantModel, ProgramFacts, tuple[str, ...]]]
    scores: dict[str, KnownScore]
    earned: tuple[OutcomeFacts, ...]
    year: int


async def _inputs(session: AsyncSession, user_id: uuid.UUID) -> _Inputs:
    goal = await repository.get_active_goal(session, user_id)
    if goal is None:
        raise GoalNotFoundError
    person = await load_person(session, user_id)
    variants = [v for v in await repository.list_variants(session, goal.id) if v.program_id is not None]
    programs = await load_programs(session, [v.program_id for v in variants if v.program_id is not None])

    # Benefits come from the profile's achievements and from the plan's own finished steps.
    plan = await repository.get_plan_of_goal(session, goal.id)
    done = tuple(
        AchievementFact(step.opportunity_id, step_result(step) or "participant")
        for step in (await repository.list_steps(session, plan.id) if plan else [])
        if step.status == StepStatus.DONE and step.opportunity_id is not None
    )
    ids = sorted({a.opportunity_id for a in (*person.achievements, *done)}, key=str)
    opportunities = {o.id: opportunity_facts(o) for o in (await catalog.get_opportunities(session, ids) if ids else [])}
    person = with_finished_steps(person, done, opportunities)

    def fundings(variant: GoalVariantModel) -> tuple[str, ...]:
        # Both gaps are shown side by side when the person considers paid tuition.
        paid = person.paid_tuition or variant.funding == FUNDING_PAID
        return (FUNDING_BUDGET, FUNDING_PAID) if paid else (FUNDING_BUDGET,)

    today = clock.today()
    grade = person.grade if person.track == "school" else None
    return _Inputs(
        variants=[(v, programs[v.program_id], fundings(v)) for v in variants if v.program_id in programs],
        scores=effective_scores(person.scores),
        earned=earned_outcomes(person, opportunities),
        year=admission_year(today, grade=grade, target_date=goal.target_date),
    )


async def get_admission(session: AsyncSession, user_id: uuid.UUID) -> list[VariantAdmission]:
    """For every program of the active goal: the person's total, last year's passing score and the gap."""
    inputs = await _inputs(session, user_id)
    return [
        VariantAdmission(
            variant_id=variant.id,
            program_id=program.id,
            funding=variant.funding,
            result=calculate_admission(
                program, inputs.scores, inputs.earned, fundings=fundings, admission_year=inputs.year
            ),
        )
        for variant, program, fundings in inputs.variants
    ]


async def run_what_if(
    session: AsyncSession, user_id: uuid.UUID, *, subject: str, delta: int, exam_kind: str = "ege"
) -> tuple[WhatIf, list[GoalVariantModel]]:
    """Shifts one subject's score in steps of 5 and returns the gap for every program before and after.

    Nothing is written: the profile, the plan and the catalog stay as they are.
    """
    inputs = await _inputs(session, user_id)
    scenario = what_if(
        [(program, fundings) for _, program, fundings in inputs.variants],
        inputs.scores,
        inputs.earned,
        subject=score_key(exam_kind, subject),
        delta=delta,
        admission_year=inputs.year,
    )
    return scenario, [variant for variant, _, _ in inputs.variants]
