"""What the profile module promises to the other modules."""

import uuid
from datetime import date

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from tests.accompaniment.fakes import FakePlanning
from tests.profile.fakes import Client, register
from tnavigator.modules.accompaniment.infrastructure.models import EventModel
from tnavigator.modules.profile import interface as profile
from tnavigator.modules.profile.domain.onboarding import InvalidHoursError, ProfileNotFoundError
from tnavigator.modules.profile.infrastructure import repository

ANSWERS = {
    "track": "spo",
    "grade": 2,
    "region": "Казань",
    "hours_per_week": 10,
    "paid_prep": True,
    "paid_tuition": False,
    "prep_budget_monthly": 2000,
    "format": "online",
}


async def skills(session: AsyncSession, *codes: str) -> None:
    for code in codes:
        await profile.ensure_skill(session, code=code, name=code.title(), domain="programming")
    await session.commit()


async def step_of(session: AsyncSession, user_id: uuid.UUID, title: str = "Курс по Python") -> uuid.UUID:
    return (await FakePlanning().add_step(session, user_id, title)).id


async def test_profile_is_none_before_onboarding(client: Client, db_session: AsyncSession) -> None:
    user_id = await register(client)

    assert await profile.get_profile(db_session, user_id) is None
    assert await profile.list_user_ids(db_session) == []


async def test_snapshot_gathers_everything_known_about_a_person(client: Client, db_session: AsyncSession) -> None:
    user_id = await register(client)
    await client.put("/api/profile", json=ANSWERS)
    await skills(db_session, "python")
    await client.post("/api/profile/skills/answers", json={"skill_code": "python", "min_level": 1, "answer": True})
    await client.post("/api/profile/exam-scores", json={"subject": "math", "score": 80, "kind": "final"})
    await client.post("/api/profile/achievements", json={"title": "Хакатон", "result": "winner"})

    snapshot = await profile.get_snapshot(db_session, user_id)

    assert snapshot.user_id == user_id
    assert snapshot.profile == profile.Profile(
        user_id=user_id,
        track=profile.Track.SPO,
        grade=2,
        region="Казань",
        hours_per_week=10,
        paid_prep=True,
        paid_tuition=False,
        prep_budget_monthly=2000,
        format=profile.StudyFormat.ONLINE,
    )
    assert snapshot.skill_levels == {"python": 1}
    assert snapshot.exam_scores == (profile.ExamScore("math", 80, profile.ExamScoreKind.FINAL, None),)
    assert [a.title for a in snapshot.achievements] == ["Хакатон"]
    assert snapshot.feed_reactions == {}


async def test_snapshot_of_an_empty_profile_is_empty_not_an_error(client: Client, db_session: AsyncSession) -> None:
    user_id = await register(client)

    snapshot = await profile.get_snapshot(db_session, user_id)

    assert snapshot.profile is None
    assert (snapshot.skill_levels, snapshot.exam_scores, snapshot.achievements) == ({}, (), ())


async def test_user_ids_list_everyone_who_finished_onboarding(client: Client, db_session: AsyncSession) -> None:
    masha = await register(client, "masha@example.com")
    await client.put("/api/profile", json=ANSWERS)
    await register(client, "petya@example.com")

    assert await profile.list_user_ids(db_session) == [masha]


async def test_ensure_skill_adds_once_and_returns_the_same_id(db_session: AsyncSession) -> None:
    first = await profile.ensure_skill(db_session, code="python", name="Python", domain="programming")
    second = await profile.ensure_skill(db_session, code="python", name="Питон", domain="other")
    await db_session.commit()

    assert first == second
    (skill,) = await repository.list_skills(db_session)
    assert (skill.name, skill.domain) == ("Python", "programming")


async def test_finished_step_adds_an_achievement_and_its_skills(client: Client, db_session: AsyncSession) -> None:
    user_id = await register(client)
    await skills(db_session, "python", "git")
    step_id = await step_of(db_session, user_id)

    await profile.record_step_result(
        db_session,
        user_id,
        step_id=step_id,
        title="Курс по Python",
        result=profile.AchievementResult.PARTICIPANT,
        skill_levels={"python": 2, "git": 1},
        obtained_on=date(2026, 12, 1),
    )
    await db_session.commit()

    (achievement,) = await profile.get_achievements(db_session, user_id)
    assert (achievement.title, achievement.step_id, achievement.obtained_on) == (
        "Курс по Python",
        step_id,
        date(2026, 12, 1),
    )
    assert await profile.get_skill_levels(db_session, user_id) == {"python": 2, "git": 1}
    by_code = {s.code: s for s in await repository.list_user_skills(db_session, user_id)}
    assert (by_code["python"].source, by_code["python"].source_ref) == (profile.SkillSource.STEP, str(step_id))


async def test_recording_the_same_step_twice_changes_nothing(client: Client, db_session: AsyncSession) -> None:
    user_id = await register(client)
    await skills(db_session, "python")
    step_id = await step_of(db_session, user_id)
    result = profile.AchievementResult.PARTICIPANT
    await profile.record_step_result(
        db_session, user_id, step_id=step_id, title="Курс", result=result, skill_levels={"python": 1}
    )

    await profile.record_step_result(
        db_session, user_id, step_id=step_id, title="Курс заново", result=result, skill_levels={"python": 3}
    )
    await db_session.commit()

    assert [a.title for a in await profile.get_achievements(db_session, user_id)] == ["Курс"]
    assert await profile.get_skill_levels(db_session, user_id) == {"python": 1}


async def test_step_result_does_not_lower_a_level_known_from_elsewhere(
    client: Client, db_session: AsyncSession
) -> None:
    user_id = await register(client)
    await skills(db_session, "python")
    await client.post("/api/profile/skills/answers", json={"skill_code": "python", "min_level": 3, "answer": True})
    step_id = await step_of(db_session, user_id)

    await profile.record_step_result(
        db_session,
        user_id,
        step_id=step_id,
        title="Курс",
        result=profile.AchievementResult.PARTICIPANT,
        skill_levels={"python": 1},
    )
    await db_session.commit()

    (skill,) = await repository.list_user_skills(db_session, user_id)
    assert (skill.level, skill.source) == (3, profile.SkillSource.ANSWER)


async def test_skill_missing_from_the_dictionary_is_skipped(client: Client, db_session: AsyncSession) -> None:
    user_id = await register(client)
    await skills(db_session, "python")
    step_id = await step_of(db_session, user_id)

    await profile.record_step_result(
        db_session,
        user_id,
        step_id=step_id,
        title="Курс",
        result=profile.AchievementResult.PARTICIPANT,
        skill_levels={"python": 1, "unknown": 2},
    )
    await db_session.commit()

    assert await profile.get_skill_levels(db_session, user_id) == {"python": 1}


async def give(session: AsyncSession, user_id: uuid.UUID, step_id: uuid.UUID, levels: dict[str, int]) -> None:
    await profile.record_step_result(
        session,
        user_id,
        step_id=step_id,
        title="Шаг",
        result=profile.AchievementResult.PARTICIPANT,
        skill_levels=levels,
    )
    await session.commit()


async def test_hard_feedback_lowers_what_the_step_gave(client: Client, db_session: AsyncSession) -> None:
    user_id = await register(client)
    await skills(db_session, "python", "git")
    step_id = await step_of(db_session, user_id)
    await give(db_session, user_id, step_id, {"python": 2})
    await client.post("/api/profile/skills/answers", json={"skill_code": "git", "min_level": 2, "answer": True})

    await profile.apply_step_feedback(db_session, user_id, step_id=step_id, feedback="hard")
    await db_session.commit()

    # Git is known from the person's own answer, the step's feedback does not touch it.
    assert await profile.get_skill_levels(db_session, user_id) == {"python": 1, "git": 2}
    by_code = {s.code: s for s in await repository.list_user_skills(db_session, user_id)}
    assert by_code["python"].source is profile.SkillSource.FEEDBACK


async def test_easy_feedback_raises_what_the_step_gave(client: Client, db_session: AsyncSession) -> None:
    user_id = await register(client)
    await skills(db_session, "python")
    step_id = await step_of(db_session, user_id)
    await give(db_session, user_id, step_id, {"python": 2})

    await profile.apply_step_feedback(db_session, user_id, step_id=step_id, feedback="easy")
    await db_session.commit()

    assert await profile.get_skill_levels(db_session, user_id) == {"python": 3}


async def test_repeated_feedback_does_not_stack(client: Client, db_session: AsyncSession) -> None:
    user_id = await register(client)
    await skills(db_session, "python")
    step_id = await step_of(db_session, user_id)
    await give(db_session, user_id, step_id, {"python": 2})

    for _ in range(3):
        await profile.apply_step_feedback(db_session, user_id, step_id=step_id, feedback="hard")
    await db_session.commit()

    assert await profile.get_skill_levels(db_session, user_id) == {"python": 1}


async def test_ok_feedback_uses_time_spent_against_the_estimate(client: Client, db_session: AsyncSession) -> None:
    user_id = await register(client)
    await skills(db_session, "python")
    step_id = await step_of(db_session, user_id)
    await give(db_session, user_id, step_id, {"python": 2})

    await profile.apply_step_feedback(
        db_session, user_id, step_id=step_id, feedback="ok", actual_hours=20, planned_hours=10
    )
    await db_session.commit()
    assert await profile.get_skill_levels(db_session, user_id) == {"python": 1}

    await profile.apply_step_feedback(
        db_session, user_id, step_id=step_id, feedback="ok", actual_hours=10, planned_hours=10
    )
    await db_session.commit()
    assert await profile.get_skill_levels(db_session, user_id) == {"python": 2}


async def test_feedback_on_another_step_changes_nothing(client: Client, db_session: AsyncSession) -> None:
    user_id = await register(client)
    await skills(db_session, "python")
    step_id = await step_of(db_session, user_id)
    other_step = await step_of(db_session, user_id, "Другой шаг")
    await give(db_session, user_id, step_id, {"python": 2})

    await profile.apply_step_feedback(db_session, user_id, step_id=other_step, feedback="hard")
    await db_session.commit()

    assert await profile.get_skill_levels(db_session, user_id) == {"python": 2}


# Hours reported outside the profile form


async def test_reported_hours_are_stored_once_and_write_no_event(client: Client, db_session: AsyncSession) -> None:
    user_id = await register(client)
    await client.put("/api/profile", json=ANSWERS)

    assert await profile.set_hours_per_week(db_session, user_id, 4) is True
    assert await profile.set_hours_per_week(db_session, user_id, 4) is False
    await db_session.commit()

    stored = await profile.get_profile(db_session, user_id)
    assert stored is not None
    assert (stored.hours_per_week, stored.region) == (4, "Казань")
    # The caller is already handling the event that carried the number: a second one would loop.
    assert (await db_session.scalars(select(EventModel))).all() == []


async def test_unrealistic_reported_hours_are_rejected(client: Client, db_session: AsyncSession) -> None:
    user_id = await register(client)
    await client.put("/api/profile", json=ANSWERS)

    with pytest.raises(InvalidHoursError):
        await profile.set_hours_per_week(db_session, user_id, 500)

    stored = await profile.get_profile(db_session, user_id)
    assert stored is not None
    assert stored.hours_per_week == 10


async def test_reported_hours_need_a_profile(client: Client, db_session: AsyncSession) -> None:
    user_id = await register(client)

    with pytest.raises(ProfileNotFoundError):
        await profile.set_hours_per_week(db_session, user_id, 4)
