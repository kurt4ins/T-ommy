"""Goals and their variants: one active goal, up to four universities with four programs each."""

import uuid
from collections import Counter
from collections.abc import Sequence
from datetime import date

from sqlalchemy.ext.asyncio import AsyncSession

from tnavigator.modules.catalog import interface as catalog
from tnavigator.modules.planning.application import clock
from tnavigator.modules.planning.application.context import load_goal_context, load_person
from tnavigator.modules.planning.application.facts import opportunity_facts
from tnavigator.modules.planning.domain.errors import (
    GoalExistsError,
    GoalNotFoundError,
    ProfileRequiredError,
    VariantInvalidError,
    VariantLimitError,
    VariantNotFoundError,
)
from tnavigator.modules.planning.domain.goals import NewVariant
from tnavigator.modules.planning.domain.reachability import target_problems
from tnavigator.modules.planning.domain.seasons import with_next_season
from tnavigator.modules.planning.domain.values import GoalStatus, GoalType, StepStatus, VariantStatus
from tnavigator.modules.planning.infrastructure import repository
from tnavigator.modules.planning.infrastructure.models import GoalModel, GoalVariantModel, PlanModel

MAX_UNIVERSITIES = 4
MAX_PROGRAMS_PER_UNIVERSITY = 4
MAX_INTERNSHIPS = 4
MAX_TITLE_LENGTH = 500


async def _check_programs(session: AsyncSession, variants: Sequence[NewVariant]) -> None:
    ids = [v.program_id for v in variants]
    if any(i is None or v.opportunity_id is not None for i, v in zip(ids, variants, strict=True)):
        raise VariantInvalidError("Для поступления в вуз вариант цели это программа вуза")
    program_ids = [i for i in ids if i is not None]
    if len(set(program_ids)) != len(program_ids):
        raise VariantInvalidError("Эта программа уже есть в цели")
    programs = {p.id: p for p in await catalog.get_programs(session, program_ids)}
    if any(i not in programs or not programs[i].is_active for i in program_ids):
        raise VariantInvalidError("Такой программы нет в каталоге")
    per_university = Counter(programs[i].organization_id for i in program_ids)
    if len(per_university) > MAX_UNIVERSITIES or max(per_university.values(), default=0) > MAX_PROGRAMS_PER_UNIVERSITY:
        raise VariantLimitError


async def _check_internships(session: AsyncSession, variants: Sequence[NewVariant]) -> None:
    if any(v.opportunity_id is None or v.program_id is not None for v in variants):
        raise VariantInvalidError("Для стажировки вариант цели это конкретная стажировка")
    ids = [v.opportunity_id for v in variants if v.opportunity_id is not None]
    if len(set(ids)) != len(ids):
        raise VariantInvalidError("Эта стажировка уже есть в цели")
    if len(ids) > MAX_INTERNSHIPS:
        raise VariantLimitError(f"В цели может быть до {MAX_INTERNSHIPS} стажировок")
    found = {o.id: o for o in await catalog.get_opportunities(session, ids)}
    if any(i not in found or found[i].kind is not catalog.OpportunityKind.INTERNSHIP for i in ids):
        raise VariantInvalidError("Такой стажировки нет в каталоге")


async def _check_variants(session: AsyncSession, goal_type: GoalType, variants: Sequence[NewVariant]) -> None:
    if goal_type is GoalType.UNIVERSITY:
        await _check_programs(session, variants)
    elif goal_type is GoalType.INTERNSHIP:
        await _check_internships(session, variants)
    elif variants:
        raise VariantInvalidError("У разведочной цели нет вариантов: она помогает выбрать настоящую цель")


def _row(goal_id: uuid.UUID, goal_type: GoalType, variant: NewVariant, priority: int) -> GoalVariantModel:
    funding = catalog.Funding(variant.funding or catalog.Funding.BUDGET) if goal_type is GoalType.UNIVERSITY else None
    return GoalVariantModel(
        goal_id=goal_id,
        program_id=variant.program_id,
        opportunity_id=variant.opportunity_id,
        funding=funding,
        priority=priority,
        status=VariantStatus.ACTIVE,
    )


async def create_goal(
    session: AsyncSession,
    user_id: uuid.UUID,
    *,
    goal_type: GoalType,
    title: str,
    target_date: date | None = None,
    variants: Sequence[NewVariant] = (),
) -> GoalModel:
    """Creates the person's active goal with its variants in the order of preference, and an empty plan."""
    title = title.strip()
    if not title or len(title) > MAX_TITLE_LENGTH:
        raise VariantInvalidError("Назови цель: от одного до 500 символов")
    if await repository.get_active_goal(session, user_id) is not None:
        raise GoalExistsError
    await _check_variants(session, goal_type, variants)
    goal = GoalModel(user_id=user_id, type=goal_type, title=title, status=GoalStatus.ACTIVE, target_date=target_date)
    session.add(goal)
    await session.flush()
    session.add_all(_row(goal.id, goal_type, variant, index) for index, variant in enumerate(variants, start=1))
    session.add(PlanModel(goal_id=goal.id))
    await session.flush()
    return goal


async def _active_goal(session: AsyncSession, user_id: uuid.UUID) -> GoalModel:
    goal = await repository.get_active_goal(session, user_id)
    if goal is None:
        raise GoalNotFoundError
    return goal


def _as_new(variant: GoalVariantModel) -> NewVariant:
    return NewVariant(variant.program_id, variant.opportunity_id, variant.funding)


async def add_variant(session: AsyncSession, user_id: uuid.UUID, variant: NewVariant) -> GoalVariantModel:
    """Adds a variant as the least preferred one. The limits hold for the goal as a whole."""
    goal = await _active_goal(session, user_id)
    current = await repository.list_variants(session, goal.id)
    await _check_variants(session, GoalType(goal.type), [*map(_as_new, current), variant])
    row = _row(goal.id, GoalType(goal.type), variant, max((v.priority for v in current), default=0) + 1)
    session.add(row)
    await session.flush()
    return row


async def remove_variant(session: AsyncSession, user_id: uuid.UUID, variant_id: uuid.UUID) -> GoalVariantModel:
    """Takes a variant out of the goal. The row stays, so that old versions of the plan keep their links."""
    goal = await _active_goal(session, user_id)
    current = await repository.list_variants(session, goal.id)
    row = next((v for v in current if v.id == variant_id), None)
    if row is None:
        raise VariantNotFoundError
    row.status = VariantStatus.REMOVED
    for index, variant in enumerate((v for v in current if v.id != variant_id), start=1):
        variant.priority = index
    await session.flush()
    return row


async def reorder_variants(
    session: AsyncSession, user_id: uuid.UUID, variant_ids: Sequence[uuid.UUID]
) -> list[GoalVariantModel]:
    """Sets the order of preference. The list must name every variant of the goal exactly once."""
    goal = await _active_goal(session, user_id)
    current = {v.id: v for v in await repository.list_variants(session, goal.id)}
    if len(variant_ids) != len(current) or set(variant_ids) != set(current):
        raise VariantInvalidError("Порядок должен перечислять все варианты цели по одному разу")
    for index, variant_id in enumerate(variant_ids, start=1):
        current[variant_id].priority = index
    await session.flush()
    return [current[i] for i in variant_ids]


async def close_goal(session: AsyncSession, user_id: uuid.UUID, status: GoalStatus = GoalStatus.ARCHIVED) -> GoalModel:
    """Marks the active goal achieved or archived. Its plan and finished steps stay in the database."""
    if status is GoalStatus.ACTIVE:
        raise VariantInvalidError("Цель можно завершить или отложить")
    goal = await _active_goal(session, user_id)
    goal.status = status
    await session.flush()
    return goal


async def unreachable_goal(session: AsyncSession, user_id: uuid.UUID) -> tuple[str, ...]:
    """Why no variant of the active goal can be reached, one line per variant.

    Empty when at least one variant can be reached, when a variant is a program (a route to it
    is decided by the planning rules, not by the program's own conditions), when the person
    has already started on the target, or when there is no goal or profile to tell by.
    """
    goal = await repository.get_active_goal(session, user_id)
    if goal is None:
        return ()
    try:
        context = await load_goal_context(session, goal, candidate_ids=())
    except (GoalNotFoundError, ProfileRequiredError):
        return ()
    started = {s.opportunity_id for s in context.steps if s.status != StepStatus.PLANNED}
    lines: list[str] = []
    for variant in context.variants:
        target = context.opportunities.get(variant.opportunity_id) if variant.opportunity_id else None
        if target is None or target.id in started:
            return ()
        problems = target_problems(target, context.person, today=context.today)
        if not problems:
            return ()
        lines.append(f"«{target.title}»: " + "; ".join(problems))
    return tuple(lines)


async def fit(
    session: AsyncSession, user_id: uuid.UUID, opportunity_ids: Sequence[uuid.UUID]
) -> dict[uuid.UUID, list[str]]:
    """What in the person's profile keeps them from each of these opportunities as a goal, in phrases.

    An opportunity the person fits has an empty list; one the catalog does not know is left out.
    Without a profile there is nothing to tell by, and every list is empty.
    """
    found = await catalog.get_opportunities(session, list(dict.fromkeys(opportunity_ids)))
    try:
        person = await load_person(session, user_id)
    except ProfileRequiredError:
        return {o.id: [] for o in found}
    today = clock.today()
    facts = with_next_season({o.id: opportunity_facts(o) for o in found}, person, today)
    return {i: target_problems(o, person, today=today) for i, o in facts.items()}
