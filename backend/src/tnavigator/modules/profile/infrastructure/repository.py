"""Queries over the profile tables."""

import uuid
from collections.abc import Sequence

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from tnavigator.modules.profile.domain.entities import Achievement, ExamScore, Profile, StoredExamScore, UserSkill
from tnavigator.modules.profile.domain.skills import SkillRecord
from tnavigator.modules.profile.domain.values import (
    AchievementResult,
    ExamScoreKind,
    Reaction,
    SkillSource,
    StudyFormat,
    Track,
)
from tnavigator.modules.profile.infrastructure.models import (
    AchievementModel,
    ExamScoreModel,
    FeedReactionModel,
    ProfileModel,
    SkillModel,
    UserSkillModel,
)


def to_profile(row: ProfileModel) -> Profile:
    return Profile(
        user_id=row.user_id,
        track=Track(row.track),
        grade=row.grade,
        region=row.region,
        hours_per_week=row.hours_per_week,
        paid_prep=row.paid_prep,
        paid_tuition=row.paid_tuition,
        prep_budget_monthly=row.prep_budget_monthly,
        format=StudyFormat(row.format),
        ready_to_relocate=row.ready_to_relocate,
    )


def to_achievement(row: AchievementModel) -> Achievement:
    return Achievement(
        id=row.id,
        title=row.title,
        result=AchievementResult(row.result),
        opportunity_id=row.opportunity_id,
        step_id=row.step_id,
        obtained_on=row.obtained_on,
    )


def to_exam_score(row: ExamScoreModel) -> ExamScore:
    return ExamScore(subject=row.subject, score=row.score, kind=ExamScoreKind(row.kind), taken_on=row.taken_on)


def to_stored_exam_score(row: ExamScoreModel) -> StoredExamScore:
    return StoredExamScore(
        id=row.id, subject=row.subject, score=row.score, kind=ExamScoreKind(row.kind), taken_on=row.taken_on
    )


# Profiles


async def get_profile_row(session: AsyncSession, user_id: uuid.UUID) -> ProfileModel | None:
    return await session.scalar(select(ProfileModel).where(ProfileModel.user_id == user_id))


async def list_profile_user_ids(session: AsyncSession) -> list[uuid.UUID]:
    return list(await session.scalars(select(ProfileModel.user_id).order_by(ProfileModel.created_at)))


# Skills


async def get_skill_row(session: AsyncSession, code: str) -> SkillModel | None:
    return await session.scalar(select(SkillModel).where(SkillModel.code == code))


async def ensure_skill(session: AsyncSession, *, code: str, name: str, domain: str) -> uuid.UUID:
    # ON CONFLICT keeps two crawler tasks adding the same skill from failing each other.
    await session.execute(
        insert(SkillModel).values(code=code, name=name, domain=domain).on_conflict_do_nothing(index_elements=["code"])
    )
    skill_id = await session.scalar(select(SkillModel.id).where(SkillModel.code == code))
    assert skill_id is not None  # noqa: S101 - just inserted or already there
    return skill_id


async def list_skills(session: AsyncSession) -> list[SkillModel]:
    return list(await session.scalars(select(SkillModel).order_by(SkillModel.domain, SkillModel.name)))


async def list_user_skills(session: AsyncSession, user_id: uuid.UUID) -> list[UserSkill]:
    rows = await session.execute(
        select(UserSkillModel, SkillModel)
        .join(SkillModel, SkillModel.id == UserSkillModel.skill_id)
        .where(UserSkillModel.user_id == user_id)
        .order_by(SkillModel.domain, SkillModel.name)
    )
    return [
        UserSkill(
            code=skill.code,
            name=skill.name,
            domain=skill.domain,
            level=user_skill.level,
            source=SkillSource(user_skill.source),
            source_ref=user_skill.source_ref,
        )
        for user_skill, skill in rows
    ]


async def get_skill_records(session: AsyncSession, user_id: uuid.UUID) -> dict[str, SkillRecord]:
    """Skill code to what is known about it. Locks the rows: levels are read, compared and written back."""
    rows = await session.execute(
        select(SkillModel.code, UserSkillModel.level, UserSkillModel.source, UserSkillModel.source_ref)
        .join(SkillModel, SkillModel.id == UserSkillModel.skill_id)
        .where(UserSkillModel.user_id == user_id)
        .with_for_update(of=UserSkillModel)
    )
    return {
        code: SkillRecord(level=level, source=SkillSource(source), source_ref=source_ref)
        for code, level, source, source_ref in rows
    }


async def save_skill_record(
    session: AsyncSession, user_id: uuid.UUID, skill_id: uuid.UUID, record: SkillRecord
) -> None:
    values = {"level": record.level, "source": record.source.value, "source_ref": record.source_ref}
    await session.execute(
        insert(UserSkillModel)
        .values(user_id=user_id, skill_id=skill_id, **values)
        .on_conflict_do_update(index_elements=["user_id", "skill_id"], set_={**values, "updated_at": func.now()})
    )


async def delete_skill_records_by_source(
    session: AsyncSession, user_id: uuid.UUID, source: SkillSource, source_ref: str
) -> None:
    await session.execute(
        delete(UserSkillModel).where(
            UserSkillModel.user_id == user_id,
            UserSkillModel.source == source.value,
            UserSkillModel.source_ref == source_ref,
        )
    )


# Achievements


async def list_achievement_rows(session: AsyncSession, user_id: uuid.UUID) -> list[AchievementModel]:
    return list(
        await session.scalars(
            select(AchievementModel)
            .where(AchievementModel.user_id == user_id)
            .order_by(AchievementModel.created_at, AchievementModel.id)
        )
    )


async def get_achievement_row(
    session: AsyncSession, user_id: uuid.UUID, achievement_id: uuid.UUID
) -> AchievementModel | None:
    return await session.scalar(
        select(AchievementModel).where(AchievementModel.id == achievement_id, AchievementModel.user_id == user_id)
    )


async def get_achievement_row_by_step(session: AsyncSession, step_id: uuid.UUID) -> AchievementModel | None:
    return await session.scalar(select(AchievementModel).where(AchievementModel.step_id == step_id).limit(1))


# Exam scores


async def list_exam_score_rows(session: AsyncSession, user_id: uuid.UUID) -> list[ExamScoreModel]:
    return list(
        await session.scalars(
            select(ExamScoreModel)
            .where(ExamScoreModel.user_id == user_id)
            .order_by(ExamScoreModel.subject, ExamScoreModel.created_at, ExamScoreModel.id)
        )
    )


async def delete_exam_scores(
    session: AsyncSession,
    user_id: uuid.UUID,
    *,
    score_id: uuid.UUID | None = None,
    subject: str | None = None,
    kind: ExamScoreKind | None = None,
) -> int:
    statement = delete(ExamScoreModel).where(ExamScoreModel.user_id == user_id)
    if score_id is not None:
        statement = statement.where(ExamScoreModel.id == score_id)
    if subject is not None:
        statement = statement.where(ExamScoreModel.subject == subject)
    if kind is not None:
        statement = statement.where(ExamScoreModel.kind == kind.value)
    result = await session.execute(statement.returning(ExamScoreModel.id))
    return len(result.all())


# Feed reactions


async def get_feed_reactions(session: AsyncSession, user_id: uuid.UUID) -> dict[uuid.UUID, Reaction]:
    rows = await session.execute(
        select(FeedReactionModel.opportunity_id, FeedReactionModel.reaction)
        .where(FeedReactionModel.user_id == user_id)
        .order_by(FeedReactionModel.created_at)
    )
    return {opportunity_id: Reaction(reaction) for opportunity_id, reaction in rows}


async def save_feed_reaction(
    session: AsyncSession, user_id: uuid.UUID, opportunity_id: uuid.UUID, reaction: Reaction
) -> None:
    await session.execute(
        insert(FeedReactionModel)
        .values(user_id=user_id, opportunity_id=opportunity_id, reaction=reaction.value)
        .on_conflict_do_update(
            index_elements=["user_id", "opportunity_id"], set_={"reaction": reaction.value, "updated_at": func.now()}
        )
    )


async def delete_feed_reaction(session: AsyncSession, user_id: uuid.UUID, opportunity_id: uuid.UUID) -> None:
    await session.execute(
        delete(FeedReactionModel).where(
            FeedReactionModel.user_id == user_id, FeedReactionModel.opportunity_id == opportunity_id
        )
    )


async def skill_ids_by_code(session: AsyncSession, codes: Sequence[str]) -> dict[str, uuid.UUID]:
    if not codes:
        return {}
    rows = await session.execute(select(SkillModel.code, SkillModel.id).where(SkillModel.code.in_(codes)))
    return {row.code: row.id for row in rows}
