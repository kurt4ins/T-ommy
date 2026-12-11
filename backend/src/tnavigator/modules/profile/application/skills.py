"""Skill levels: the dictionary, yes/no answers, results and feedback of finished steps."""

import logging
import uuid
from datetime import date

from sqlalchemy.ext.asyncio import AsyncSession

from tnavigator.modules.profile.domain import skills as rules
from tnavigator.modules.profile.domain.entities import UserSkill
from tnavigator.modules.profile.domain.skills import SkillNotFoundError, SkillRecord
from tnavigator.modules.profile.domain.values import AchievementResult, SkillSource
from tnavigator.modules.profile.infrastructure import repository
from tnavigator.modules.profile.infrastructure.models import AchievementModel

logger = logging.getLogger(__name__)


async def answer_skill_question(
    session: AsyncSession, user_id: uuid.UUID, *, skill_code: str, min_level: int, has: bool
) -> UserSkill:
    """Records a yes/no answer to "can you do this at this level?", asked when a route needs it."""
    skill = await repository.get_skill_row(session, skill_code)
    if skill is None:
        raise SkillNotFoundError
    current = (await repository.get_skill_records(session, user_id)).get(skill_code)
    record = rules.answered(current, min_level=min_level, has=has)
    if record is not None:
        await repository.save_skill_record(session, user_id, skill.id, record)
    known = record or current
    assert known is not None  # noqa: S101 - an answer always leaves a record
    return UserSkill(
        code=skill.code,
        name=skill.name,
        domain=skill.domain,
        level=known.level,
        source=known.source,
        source_ref=known.source_ref,
    )


async def raise_levels(
    session: AsyncSession, user_id: uuid.UUID, levels: dict[str, int], *, source: SkillSource, source_ref: str
) -> None:
    """Applies the levels an achievement or a step gave. A level only goes up."""
    if not levels:
        return
    skill_ids = await repository.skill_ids_by_code(session, list(levels))
    records = await repository.get_skill_records(session, user_id)
    for code, level in levels.items():
        skill_id = skill_ids.get(code)
        if skill_id is None:
            # The catalog adds skills to the dictionary before it publishes; a miss is its bug, not the person's.
            logger.warning("Skill %s is not in the dictionary, skipped for user %s", code, user_id)
            continue
        record = rules.gained(records.get(code), level, source, source_ref)
        if record is not None:
            await repository.save_skill_record(session, user_id, skill_id, record)


async def record_step_result(
    session: AsyncSession,
    user_id: uuid.UUID,
    *,
    step_id: uuid.UUID,
    title: str,
    result: AchievementResult,
    opportunity_id: uuid.UUID | None = None,
    skill_levels: dict[str, int] | None = None,
    obtained_on: date | None = None,
) -> None:
    if await repository.get_achievement_row_by_step(session, step_id) is not None:
        return
    session.add(
        AchievementModel(
            user_id=user_id,
            opportunity_id=opportunity_id,
            title=title[:500],
            result=result.value,
            obtained_on=obtained_on,
            step_id=step_id,
        )
    )
    await session.flush()
    await raise_levels(
        session, user_id, skill_levels or {}, source=SkillSource.STEP, source_ref=rules.step_ref(step_id)
    )


async def apply_step_feedback(
    session: AsyncSession,
    user_id: uuid.UUID,
    *,
    step_id: uuid.UUID,
    feedback: str,
    actual_hours: int | None = None,
    planned_hours: int | None = None,
) -> None:
    """Moves the levels of the skills this step gave one notch up or down.

    Skills known from a stronger source are not touched. Repeating the call, or changing
    the feedback, re-adjusts from the level the step gave rather than stacking.
    """
    delta = rules.feedback_delta(feedback, actual_hours=actual_hours, planned_hours=planned_hours)
    records = await repository.get_skill_records(session, user_id)
    touched: dict[str, SkillRecord] = {}
    for code, record in records.items():
        new = rules.adjusted(record, step_id, delta)
        if new is not None and new != record:
            touched[code] = new
    skill_ids = await repository.skill_ids_by_code(session, list(touched))
    for code, record in touched.items():
        await repository.save_skill_record(session, user_id, skill_ids[code], record)
