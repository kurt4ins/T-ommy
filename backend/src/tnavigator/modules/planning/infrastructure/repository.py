"""Queries to the planning module's own tables."""

import uuid
from collections.abc import Sequence

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from tnavigator.modules.planning.domain.graph import GraphEdge, GraphLink, GraphStep, PlanGraph
from tnavigator.modules.planning.domain.ownprep import planning_opportunity_id
from tnavigator.modules.planning.domain.values import (
    EdgeReason,
    GoalStatus,
    PlanVersionStatus,
    StepStatus,
    VariantStatus,
)
from tnavigator.modules.planning.infrastructure.models import (
    GoalModel,
    GoalVariantModel,
    PlanModel,
    PlanVersionModel,
    PlanVersionStepModel,
    StepEdgeModel,
    StepModel,
    StepVariantLinkModel,
)


async def get_active_goal(session: AsyncSession, user_id: uuid.UUID) -> GoalModel | None:
    query = select(GoalModel).where(GoalModel.user_id == user_id, GoalModel.status == GoalStatus.ACTIVE)
    return (await session.scalars(query)).one_or_none()


async def get_goal(session: AsyncSession, goal_id: uuid.UUID) -> GoalModel | None:
    return await session.get(GoalModel, goal_id)


async def list_variants(
    session: AsyncSession, goal_id: uuid.UUID, *, include_removed: bool = False
) -> list[GoalVariantModel]:
    query = select(GoalVariantModel).where(GoalVariantModel.goal_id == goal_id)
    if not include_removed:
        query = query.where(GoalVariantModel.status == VariantStatus.ACTIVE)
    return list(await session.scalars(query.order_by(GoalVariantModel.priority, GoalVariantModel.created_at)))


async def get_plan_of_goal(session: AsyncSession, goal_id: uuid.UUID) -> PlanModel | None:
    return (await session.scalars(select(PlanModel).where(PlanModel.goal_id == goal_id))).one_or_none()


async def get_plan(session: AsyncSession, plan_id: uuid.UUID, *, lock: bool = False) -> PlanModel | None:
    """With ``lock`` the row is held until the end of the transaction, so two accepts cannot interleave."""
    query = select(PlanModel).where(PlanModel.id == plan_id)
    if lock:
        query = query.with_for_update()
    return (await session.scalars(query.execution_options(populate_existing=True))).one_or_none()


async def get_plan_owner(session: AsyncSession, plan_id: uuid.UUID) -> uuid.UUID | None:
    query = select(GoalModel.user_id).join(PlanModel, PlanModel.goal_id == GoalModel.id).where(PlanModel.id == plan_id)
    return (await session.scalars(query)).one_or_none()


async def get_version(session: AsyncSession, version_id: uuid.UUID) -> PlanVersionModel | None:
    return await session.get(PlanVersionModel, version_id)


async def list_versions(
    session: AsyncSession, plan_id: uuid.UUID, *, status: PlanVersionStatus | None = None
) -> list[PlanVersionModel]:
    query = select(PlanVersionModel).where(PlanVersionModel.plan_id == plan_id)
    if status is not None:
        query = query.where(PlanVersionModel.status == status)
    return list(await session.scalars(query.order_by(PlanVersionModel.number)))


async def next_version_number(session: AsyncSession, plan_id: uuid.UUID) -> int:
    query = select(func.coalesce(func.max(PlanVersionModel.number), 0)).where(PlanVersionModel.plan_id == plan_id)
    return int((await session.scalars(query)).one()) + 1


async def list_steps(session: AsyncSession, plan_id: uuid.UUID) -> list[StepModel]:
    query = select(StepModel).where(StepModel.plan_id == plan_id).order_by(StepModel.created_at, StepModel.id)
    return list(await session.scalars(query))


async def get_step(session: AsyncSession, step_id: uuid.UUID, *, lock: bool = False) -> StepModel | None:
    query = select(StepModel).where(StepModel.id == step_id)
    if lock:
        query = query.with_for_update()
    return (await session.scalars(query.execution_options(populate_existing=True))).one_or_none()


async def list_schedule(session: AsyncSession, version_id: uuid.UUID) -> list[PlanVersionStepModel]:
    query = select(PlanVersionStepModel).where(PlanVersionStepModel.plan_version_id == version_id)
    return list(await session.scalars(query))


async def latest_schedules(session: AsyncSession, plan_id: uuid.UUID) -> dict[uuid.UUID, PlanVersionStepModel]:
    """For every step of the plan, its schedule in the latest version that has it."""
    query = (
        select(PlanVersionStepModel)
        .join(PlanVersionModel, PlanVersionModel.id == PlanVersionStepModel.plan_version_id)
        .where(PlanVersionModel.plan_id == plan_id)
        .order_by(PlanVersionModel.number)
    )
    return {row.step_id: row for row in await session.scalars(query)}


async def list_edges(session: AsyncSession, version_id: uuid.UUID) -> list[StepEdgeModel]:
    query = select(StepEdgeModel).where(StepEdgeModel.plan_version_id == version_id)
    return list(await session.scalars(query.order_by(StepEdgeModel.from_step_id, StepEdgeModel.to_step_id)))


async def list_links(session: AsyncSession, version_id: uuid.UUID) -> list[StepVariantLinkModel]:
    query = select(StepVariantLinkModel).where(StepVariantLinkModel.plan_version_id == version_id)
    return list(
        await session.scalars(query.order_by(StepVariantLinkModel.step_id, StepVariantLinkModel.goal_variant_id))
    )


async def load_graph(session: AsyncSession, version_id: uuid.UUID, steps: Sequence[StepModel]) -> PlanGraph:
    """A stored version as the graph the planning rules work with."""
    by_id = {step.id: step for step in steps}
    schedule = sorted(
        await list_schedule(session, version_id), key=lambda row: (by_id[row.step_id].title, str(row.step_id))
    )
    return PlanGraph(
        steps=tuple(
            GraphStep(
                key=row.step_id,
                opportunity_id=planning_opportunity_id(
                    by_id[row.step_id].opportunity_id, by_id[row.step_id].kind, by_id[row.step_id].title
                ),
                kind=by_id[row.step_id].kind,
                title=by_id[row.step_id].title,
                status=StepStatus(by_id[row.step_id].status),
                week_start=row.week_start,
                week_end=row.week_end,
                deadline_on=row.deadline_on,
                hours_planned=row.hours_planned,
                priority=row.priority,
                serves_variants_count=row.serves_variants_count,
            )
            for row in schedule
        ),
        edges=tuple(
            GraphEdge(edge.from_step_id, edge.to_step_id, EdgeReason(edge.reason))
            for edge in await list_edges(session, version_id)
        ),
        links=tuple(
            GraphLink(link.step_id, link.goal_variant_id, link.outcome_id)
            for link in await list_links(session, version_id)
        ),
    )


async def find_plan_ids_using(
    session: AsyncSession, *, opportunity_ids: Sequence[uuid.UUID], program_ids: Sequence[uuid.UUID]
) -> list[uuid.UUID]:
    """Plans of active goals whose accepted version uses these opportunities, or whose variants are these."""
    active = (
        select(PlanModel.id)
        .join(GoalModel, GoalModel.id == PlanModel.goal_id)
        .where(GoalModel.status == GoalStatus.ACTIVE, PlanModel.accepted_version_id.is_not(None))
    )
    found: set[uuid.UUID] = set()
    if opportunity_ids:
        by_step = (
            active.join(PlanVersionStepModel, PlanVersionStepModel.plan_version_id == PlanModel.accepted_version_id)
            .join(StepModel, StepModel.id == PlanVersionStepModel.step_id)
            .where(StepModel.opportunity_id.in_(opportunity_ids))
        )
        found.update(await session.scalars(by_step))
    variant_filters = []
    if opportunity_ids:
        variant_filters.append(GoalVariantModel.opportunity_id.in_(opportunity_ids))
    if program_ids:
        variant_filters.append(GoalVariantModel.program_id.in_(program_ids))
    for condition in variant_filters:
        by_variant = active.join(GoalVariantModel, GoalVariantModel.goal_id == GoalModel.id).where(
            GoalVariantModel.status == VariantStatus.ACTIVE, condition
        )
        found.update(await session.scalars(by_variant))
    return sorted(found, key=str)
