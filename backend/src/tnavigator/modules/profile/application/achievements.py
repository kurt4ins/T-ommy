"""Achievements a person adds: picked from the catalog or written in one line."""

import uuid
from datetime import date

from sqlalchemy.ext.asyncio import AsyncSession

from tnavigator.modules.catalog import interface as catalog
from tnavigator.modules.profile.application import events
from tnavigator.modules.profile.application.skills import raise_levels
from tnavigator.modules.profile.domain import records as rules
from tnavigator.modules.profile.domain.entities import AchievementDetails, Benefit
from tnavigator.modules.profile.domain.records import AchievementNotFoundError, OpportunityNotFoundError
from tnavigator.modules.profile.domain.skills import condition_met
from tnavigator.modules.profile.domain.values import AchievementResult, SkillSource
from tnavigator.modules.profile.infrastructure import repository
from tnavigator.modules.profile.infrastructure.models import AchievementModel

EVENT_ACHIEVEMENT_ADDED = "achievement_added"

_BENEFIT_TYPES = frozenset(
    {catalog.OutcomeType.ADMISSION_WITHOUT_EXAMS, catalog.OutcomeType.EXAM_100, catalog.OutcomeType.EXTRA_POINTS}
)


def _skill_levels(opportunity: catalog.Opportunity, result: AchievementResult) -> dict[str, int]:
    """Skills the opportunity gives for this result. Of several outcomes for one skill the highest counts."""
    levels: dict[str, int] = {}
    for outcome in opportunity.outcomes:
        if outcome.type is not catalog.OutcomeType.SKILL or outcome.skill_code is None or outcome.level is None:
            continue
        if condition_met(outcome.condition, result):
            levels[outcome.skill_code] = max(levels.get(outcome.skill_code, 0), outcome.level)
    return levels


def _benefits(opportunity: catalog.Opportunity, result: AchievementResult) -> tuple[Benefit, ...]:
    return tuple(
        Benefit(
            type=outcome.type.value,
            program_id=outcome.program_id,
            subject=outcome.subject,
            points=outcome.points,
            confirm_min_score=outcome.confirm_min_score,
        )
        for outcome in opportunity.outcomes
        if outcome.type in _BENEFIT_TYPES and condition_met(outcome.condition, result)
    )


async def _opportunities(session: AsyncSession, ids: set[uuid.UUID]) -> dict[uuid.UUID, catalog.Opportunity]:
    if not ids:
        return {}
    return {opportunity.id: opportunity for opportunity in await catalog.get_opportunities(session, sorted(ids))}


async def add_achievement(
    session: AsyncSession,
    user_id: uuid.UUID,
    *,
    result: AchievementResult,
    today: date,
    opportunity_id: uuid.UUID | None = None,
    title: str | None = None,
    obtained_on: date | None = None,
    link: str | None = None,
) -> AchievementDetails:
    """With ``opportunity_id`` the title, skills and benefits come from the catalog; otherwise ``title`` is required."""
    rules.check_selectable_result(result)
    rules.check_not_future(obtained_on, today)
    link = rules.clean_link(link)

    opportunity = None
    if opportunity_id is not None:
        opportunity = (await _opportunities(session, {opportunity_id})).get(opportunity_id)
        if opportunity is None:
            raise OpportunityNotFoundError
    row = AchievementModel(
        user_id=user_id,
        opportunity_id=opportunity_id,
        title=opportunity.title[: rules.MAX_TITLE_LENGTH] if opportunity else rules.clean_title(title),
        result=result.value,
        obtained_on=obtained_on,
        link=link,
    )
    session.add(row)
    await session.flush()

    benefits: tuple[Benefit, ...] = ()
    if opportunity is not None:
        await raise_levels(
            session, user_id, _skill_levels(opportunity, result), source=SkillSource.ACHIEVEMENT, source_ref=str(row.id)
        )
        benefits = _benefits(opportunity, result)
    await events.report(
        session,
        EVENT_ACHIEVEMENT_ADDED,
        user_id,
        {
            "achievement_id": str(row.id),
            "opportunity_id": str(opportunity_id) if opportunity_id else None,
            "result": result.value,
        },
    )
    return AchievementDetails(achievement=repository.to_achievement(row), link=row.link, benefits=benefits)


async def list_achievements(session: AsyncSession, user_id: uuid.UUID) -> list[AchievementDetails]:
    rows = await repository.list_achievement_rows(session, user_id)
    opportunities = await _opportunities(session, {row.opportunity_id for row in rows if row.opportunity_id})
    details = []
    for row in rows:
        opportunity = opportunities.get(row.opportunity_id) if row.opportunity_id else None
        benefits = _benefits(opportunity, AchievementResult(row.result)) if opportunity else ()
        details.append(AchievementDetails(achievement=repository.to_achievement(row), link=row.link, benefits=benefits))
    return details


async def remove_achievement(session: AsyncSession, user_id: uuid.UUID, achievement_id: uuid.UUID) -> None:
    """Removes an achievement the person added. What a finished step gave stays: progress is never deleted."""
    row = await repository.get_achievement_row(session, user_id, achievement_id)
    if row is None or row.step_id is not None:
        raise AchievementNotFoundError
    await repository.delete_skill_records_by_source(session, user_id, SkillSource.ACHIEVEMENT, str(row.id))
    await session.delete(row)
    await session.flush()

    # The removed achievement may have hidden a lower level given by another one.
    remaining = [
        r for r in await repository.list_achievement_rows(session, user_id) if r.opportunity_id and not r.step_id
    ]
    opportunities = await _opportunities(session, {r.opportunity_id for r in remaining if r.opportunity_id})
    for other in remaining:
        opportunity = opportunities.get(other.opportunity_id) if other.opportunity_id else None
        if opportunity is not None:
            await raise_levels(
                session,
                user_id,
                _skill_levels(opportunity, AchievementResult(other.result)),
                source=SkillSource.ACHIEVEMENT,
                source_ref=str(other.id),
            )
