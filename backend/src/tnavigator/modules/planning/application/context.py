"""Gathers everything the planning rules need about a person's goal: profile, catalog facts, the plan's steps."""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

from sqlalchemy.ext.asyncio import AsyncSession

from tnavigator.modules.catalog import interface as catalog
from tnavigator.modules.planning.application import clock
from tnavigator.modules.planning.application.facts import opportunity_facts, person_facts, program_facts
from tnavigator.modules.planning.domain.admission import admission_year
from tnavigator.modules.planning.domain.builder import ExistingStep, VariantTarget
from tnavigator.modules.planning.domain.errors import GoalNotFoundError, ProfileRequiredError
from tnavigator.modules.planning.domain.facts import (
    RESULT_RANK,
    AchievementFact,
    OpportunityFacts,
    Person,
    ProgramFacts,
    with_finished_steps,
)
from tnavigator.modules.planning.domain.ownprep import own_preparations, planning_opportunity_id
from tnavigator.modules.planning.domain.seasons import with_next_season
from tnavigator.modules.planning.domain.values import GoalType, StepStatus
from tnavigator.modules.planning.infrastructure import repository
from tnavigator.modules.planning.infrastructure.models import (
    GoalModel,
    GoalVariantModel,
    PlanModel,
    PlanVersionModel,
    StepModel,
)
from tnavigator.modules.profile import interface as profile

CANDIDATE_LIMIT = 1000
"""How many published opportunities are considered when the caller does not name candidates."""


@dataclass(frozen=True, slots=True)
class PlanningContext:
    goal: GoalModel
    variants: tuple[GoalVariantModel, ...]
    plan: PlanModel
    accepted: PlanVersionModel | None
    steps: tuple[StepModel, ...]
    person: Person
    """The profile as it is, without the plan's own finished steps."""
    programs: dict[uuid.UUID, ProgramFacts]
    opportunities: dict[uuid.UUID, OpportunityFacts]
    excluded: frozenset[uuid.UUID]
    preferred: frozenset[uuid.UUID]
    today: date

    @property
    def goal_type(self) -> GoalType:
        return GoalType(self.goal.type)

    @property
    def targets(self) -> tuple[VariantTarget, ...]:
        return tuple(
            VariantTarget(
                id=v.id,
                priority=v.priority,
                program=self.programs.get(v.program_id) if v.program_id else None,
                opportunity_id=v.opportunity_id,
                funding=v.funding,
            )
            for v in self.variants
            # A program the catalog no longer knows cannot be planned for.
            if v.opportunity_id is not None or v.program_id in self.programs
        )

    @property
    def admission_year(self) -> int | None:
        if self.goal_type is not GoalType.UNIVERSITY:
            return None
        grade = self.person.grade if self.person.track == "school" else None
        return admission_year(self.today, grade=grade, target_date=self.goal.target_date)

    @property
    def person_with_steps(self) -> Person:
        """The person with the plan's finished steps counted in, for checking requirements."""
        done = tuple(
            AchievementFact(step.opportunity_id, step_result(step) or "participant")
            for step in self.steps
            if step.status == StepStatus.DONE and step.opportunity_id is not None
        )
        return with_finished_steps(self.person, done, self.opportunities)


def step_result(step: StepModel) -> str | None:
    """The rank of the stored result (participant, prize winner, winner), if the person entered one."""
    value = (step.result or {}).get("result")
    return value if isinstance(value, str) and value in RESULT_RANK else None


async def load_person(session: AsyncSession, user_id: uuid.UUID) -> Person:
    answers = await profile.get_profile(session, user_id)
    if answers is None:
        raise ProfileRequiredError
    return person_facts(
        answers,
        skill_levels=await profile.get_skill_levels(session, user_id),
        scores=await profile.get_exam_scores(session, user_id),
        achievements=await profile.get_achievements(session, user_id),
    )


async def load_programs(session: AsyncSession, program_ids: Sequence[uuid.UUID]) -> dict[uuid.UUID, ProgramFacts]:
    programs = await catalog.get_programs(session, list(program_ids)) if program_ids else []
    return {
        program.id: program_facts(
            program,
            await catalog.get_admission_stats(session, program.id),
            await catalog.get_exam_requirements(session, program.id),
        )
        for program in programs
    }


async def _load_opportunities(
    session: AsyncSession, needed: set[uuid.UUID], candidate_ids: Sequence[uuid.UUID] | None
) -> dict[uuid.UUID, OpportunityFacts]:
    if candidate_ids is None:
        found = await catalog.search_opportunities(session, catalog.OpportunityFilter(), limit=CANDIDATE_LIMIT)
    else:
        found = []
        needed = needed | set(candidate_ids)
    missing = needed - {o.id for o in found}
    if missing:
        found = [*found, *await catalog.get_opportunities(session, sorted(missing, key=str))]
    return {o.id: opportunity_facts(o) for o in found}


async def load_context(
    session: AsyncSession, user_id: uuid.UUID, *, candidate_ids: Sequence[uuid.UUID] | None = None
) -> PlanningContext:
    """Everything about the person's active goal.

    Candidates are the opportunities named by the caller (the agent picks them with the catalog's
    tools), or all published ones. The goal's own opportunities, the plan's steps and the
    person's achievements are always included.
    """
    goal = await repository.get_active_goal(session, user_id)
    if goal is None:
        raise GoalNotFoundError
    return await load_goal_context(session, goal, candidate_ids=candidate_ids)


async def load_goal_context(
    session: AsyncSession, goal: GoalModel, *, candidate_ids: Sequence[uuid.UUID] | None = None
) -> PlanningContext:
    plan = await repository.get_plan_of_goal(session, goal.id)
    if plan is None:
        raise GoalNotFoundError
    variants = await repository.list_variants(session, goal.id)
    steps = await repository.list_steps(session, plan.id)
    person = await load_person(session, goal.user_id)
    needed = {v.opportunity_id for v in variants if v.opportunity_id is not None}
    needed |= {s.opportunity_id for s in steps if s.opportunity_id is not None}
    needed |= {a.opportunity_id for a in person.achievements}
    reactions = await profile.get_feed_reactions(session, goal.user_id) if goal.type == GoalType.EXPLORATION else {}
    programs = await load_programs(session, [v.program_id for v in variants if v.program_id is not None])
    opportunities = await _load_opportunities(session, needed, candidate_ids)
    # A subject without a course in the catalog is still prepared for, on one's own.
    opportunities |= {o.id: o for o in own_preparations(programs.values())}
    today = clock.today()
    # An olympiad the person has a step or a result in belongs to the season it happened in.
    taken = {s.opportunity_id for s in steps if s.opportunity_id is not None and s.status != StepStatus.PLANNED}
    taken |= {a.opportunity_id for a in person.achievements}
    opportunities = with_next_season(opportunities, person, today, taken=taken)
    return PlanningContext(
        goal=goal,
        variants=tuple(variants),
        plan=plan,
        accepted=await repository.get_version(session, plan.accepted_version_id) if plan.accepted_version_id else None,
        steps=tuple(steps),
        person=person,
        programs=programs,
        opportunities=opportunities,
        excluded=frozenset(i for i, r in reactions.items() if r is profile.Reaction.DISLIKE),
        preferred=frozenset(i for i, r in reactions.items() if r is profile.Reaction.LIKE),
        today=today,
    )


async def existing_steps(session: AsyncSession, context: PlanningContext) -> tuple[ExistingStep, ...]:
    """The plan's steps with their weeks in the accepted version, or in the latest version that had them."""
    latest = await repository.latest_schedules(session, context.plan.id)
    if context.accepted is not None:
        latest |= {row.step_id: row for row in await repository.list_schedule(session, context.accepted.id)}
    return tuple(
        ExistingStep(
            id=step.id,
            opportunity_id=planning_opportunity_id(step.opportunity_id, step.kind, step.title),
            status=StepStatus(step.status),
            result=step_result(step),
            slot=(latest[step.id].week_start, latest[step.id].week_end) if step.id in latest else None,
            hours_planned=latest[step.id].hours_planned if step.id in latest else None,
        )
        for step in context.steps
    )
