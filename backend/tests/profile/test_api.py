"""The profile over HTTP: onboarding answers, achievements, exam scores, skills and feed reactions."""

import uuid
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from tests.profile.fakes import Client, FakeCatalog, benefit_outcome, register, skill_outcome
from tnavigator.modules.accompaniment.infrastructure.models import EventModel, OutboxModel
from tnavigator.modules.catalog import interface as catalog
from tnavigator.modules.profile import interface as profile

ANSWERS = {
    "track": "school",
    "grade": 10,
    "region": "Москва",
    "hours_per_week": 8,
    "paid_prep": False,
    "paid_tuition": True,
}
TODAY = datetime.now(UTC).date()


async def events_of(session: AsyncSession, type_: str) -> list[EventModel]:
    return list(await session.scalars(select(EventModel).where(EventModel.type == type_)))


async def add_skill(session: AsyncSession, code: str = "python", name: str = "Python") -> None:
    await profile.ensure_skill(session, code=code, name=name, domain="programming")
    await session.commit()


# Onboarding answers


async def test_profile_is_missing_until_onboarding_answers_are_saved(client: Client) -> None:
    await register(client)

    response = await client.get("/api/profile")

    assert response.status_code == 404
    assert response.json()["code"] == "profile_not_found"


async def test_onboarding_answers_are_saved_after_registration(client: Client, db_session: AsyncSession) -> None:
    user_id = await register(client)

    response = await client.put("/api/profile", json=ANSWERS)

    assert response.status_code == 200
    assert response.json() == {**ANSWERS, "prep_budget_monthly": None, "format": "any", "ready_to_relocate": None}
    assert (await client.get("/api/profile")).json() == response.json()
    stored = await profile.get_profile(db_session, user_id)
    assert stored is not None
    assert stored.track is profile.Track.SCHOOL
    assert stored.paid_tuition is True


async def test_saving_answers_for_the_first_time_is_not_news(client: Client, db_session: AsyncSession) -> None:
    await register(client)

    await client.put("/api/profile", json=ANSWERS)

    assert (await db_session.scalars(select(EventModel))).all() == []


async def test_invalid_answers_are_rejected_with_a_reason(client: Client) -> None:
    await register(client)

    response = await client.put("/api/profile", json={**ANSWERS, "grade": 12})

    assert response.status_code == 422
    assert response.json()["code"] == "invalid_grade"
    assert (await client.get("/api/profile")).status_code == 404


async def test_profile_requires_sign_in(client: Client) -> None:
    assert (await client.get("/api/profile")).status_code == 401
    assert (await client.put("/api/profile", json=ANSWERS)).status_code == 401


async def test_editing_changes_only_the_given_answers(client: Client) -> None:
    await register(client)
    await client.put("/api/profile", json={**ANSWERS, "paid_prep": True, "prep_budget_monthly": 3000})

    response = await client.patch("/api/profile", json={"region": "Казань", "format": "online"})

    assert response.status_code == 200
    body = response.json()
    assert (body["region"], body["format"]) == ("Казань", "online")
    assert (body["grade"], body["prep_budget_monthly"]) == (10, 3000)


async def test_editing_can_clear_the_budget(client: Client) -> None:
    await register(client)
    await client.put("/api/profile", json={**ANSWERS, "paid_prep": True, "prep_budget_monthly": 3000})

    response = await client.patch("/api/profile", json={"prep_budget_monthly": None})

    assert response.json()["prep_budget_monthly"] is None


async def test_editing_before_onboarding_is_not_found(client: Client) -> None:
    await register(client)

    assert (await client.patch("/api/profile", json={"grade": 11})).status_code == 404


async def test_edited_answers_are_validated_together_with_the_stored_ones(client: Client) -> None:
    await register(client)
    await client.put("/api/profile", json=ANSWERS)

    response = await client.patch("/api/profile", json={"track": "spo"})

    # Grade 10 is fine for school and impossible as an SPO year.
    assert response.status_code == 422
    assert (await client.get("/api/profile")).json()["track"] == "school"


async def test_changed_hours_are_reported_as_an_event(client: Client, db_session: AsyncSession) -> None:
    user_id = await register(client)
    await client.put("/api/profile", json=ANSWERS)

    await client.patch("/api/profile", json={"hours_per_week": 4})

    (event,) = await events_of(db_session, "time_changed")
    assert (event.origin, event.user_id) == ("user", user_id)
    assert event.payload == {"hours_per_week": {"old": 8, "new": 4}}
    assert len((await db_session.scalars(select(OutboxModel))).all()) == 1


async def test_readiness_to_move_is_stored_and_reported_as_news_for_the_plan(
    client: Client, db_session: AsyncSession
) -> None:
    await register(client)
    await client.put("/api/profile", json={**ANSWERS, "ready_to_relocate": False})

    response = await client.patch("/api/profile", json={"ready_to_relocate": True})

    assert response.json()["ready_to_relocate"] is True
    (event,) = await events_of(db_session, "profile_changed")
    assert event.payload == {"changed": {"ready_to_relocate": {"old": False, "new": True}}}


async def test_changed_plan_relevant_answers_are_reported_as_an_event(client: Client, db_session: AsyncSession) -> None:
    await register(client)
    await client.put("/api/profile", json=ANSWERS)

    await client.patch("/api/profile", json={"paid_tuition": False, "grade": 11})

    (event,) = await events_of(db_session, "profile_changed")
    assert event.payload == {"changed": {"grade": {"old": 10, "new": 11}, "paid_tuition": {"old": True, "new": False}}}


async def test_saving_the_same_answers_again_reports_nothing(client: Client, db_session: AsyncSession) -> None:
    await register(client)
    await client.put("/api/profile", json=ANSWERS)

    await client.put("/api/profile", json=ANSWERS)
    await client.patch("/api/profile", json={"grade": 10})

    assert (await db_session.scalars(select(EventModel))).all() == []


# Achievements


async def test_catalog_achievement_brings_skills_and_benefits(
    client: Client, db_session: AsyncSession, fake_catalog: FakeCatalog
) -> None:
    user_id = await register(client)
    await add_skill(db_session, "algorithms", "Алгоритмы")
    opportunity = await fake_catalog.add(
        db_session,
        outcomes=[
            skill_outcome("algorithms", 2, catalog.OutcomeCondition.PARTICIPATION),
            skill_outcome("algorithms", 3, catalog.OutcomeCondition.WINNER),
            benefit_outcome(
                catalog.OutcomeType.EXAM_100,
                catalog.OutcomeCondition.PRIZE_WINNER,
                subject="информатика",
                confirm_min_score=75,
            ),
            benefit_outcome(catalog.OutcomeType.ADMISSION_WITHOUT_EXAMS, catalog.OutcomeCondition.WINNER),
        ],
    )

    response = await client.post(
        "/api/profile/achievements",
        json={"opportunity_id": str(opportunity.id), "result": "prize_winner", "obtained_on": "2026-03-01"},
    )

    assert response.status_code == 201
    body = response.json()
    assert body["title"] == opportunity.title
    assert body["benefits"] == [
        {"type": "exam_100", "program_id": None, "subject": "информатика", "points": None, "confirm_min_score": 75}
    ]
    assert await profile.get_skill_levels(db_session, user_id) == {"algorithms": 2}
    (skill,) = (await client.get("/api/profile/skills")).json()
    assert (skill["code"], skill["level"], skill["source"]) == ("algorithms", 2, "achievement")
    assert (await client.get("/api/profile/achievements")).json() == [body]


async def test_manual_achievement_needs_only_a_title(client: Client, db_session: AsyncSession) -> None:
    user_id = await register(client)

    response = await client.post(
        "/api/profile/achievements",
        json={"title": "Школьный хакатон", "result": "winner", "link": "https://example.com/diploma"},
    )

    assert response.status_code == 201
    body = response.json()
    assert (body["title"], body["opportunity_id"], body["benefits"]) == ("Школьный хакатон", None, [])
    assert body["link"] == "https://example.com/diploma"
    (achievement,) = await profile.get_achievements(db_session, user_id)
    assert (achievement.title, achievement.result) == ("Школьный хакатон", profile.AchievementResult.WINNER)
    assert await profile.get_skill_levels(db_session, user_id) == {}


async def test_achievement_without_catalog_entry_and_title_is_rejected(client: Client) -> None:
    await register(client)

    response = await client.post("/api/profile/achievements", json={"result": "participant"})

    assert response.status_code == 422
    assert response.json()["code"] == "invalid_achievement"


async def test_score_result_is_not_offered(client: Client) -> None:
    await register(client)

    response = await client.post("/api/profile/achievements", json={"title": "Пробник", "result": "score"})

    assert response.status_code == 422
    assert response.json()["code"] == "achievement_result_not_offered"


async def test_achievement_from_unknown_opportunity_is_not_found(client: Client, fake_catalog: FakeCatalog) -> None:
    await register(client)

    response = await client.post(
        "/api/profile/achievements", json={"opportunity_id": str(uuid.uuid4()), "result": "participant"}
    )

    assert response.status_code == 404
    assert response.json()["code"] == "opportunity_not_found"


async def test_achievement_cannot_be_dated_in_the_future(client: Client) -> None:
    await register(client)
    tomorrow = (TODAY + timedelta(days=2)).isoformat()

    response = await client.post(
        "/api/profile/achievements", json={"title": "Хакатон", "result": "winner", "obtained_on": tomorrow}
    )

    assert response.status_code == 422
    assert response.json()["code"] == "date_in_future"


async def test_new_achievement_is_reported_as_an_event(client: Client, db_session: AsyncSession) -> None:
    user_id = await register(client)

    created = await client.post("/api/profile/achievements", json={"title": "Хакатон", "result": "winner"})

    (event,) = await events_of(db_session, "achievement_added")
    assert event.user_id == user_id
    assert event.payload == {"achievement_id": created.json()["id"], "opportunity_id": None, "result": "winner"}


async def test_removing_an_achievement_takes_back_the_skills_it_gave(
    client: Client, db_session: AsyncSession, fake_catalog: FakeCatalog
) -> None:
    user_id = await register(client)
    await add_skill(db_session, "algorithms", "Алгоритмы")
    weaker = await fake_catalog.add(db_session, "Школьный этап", [skill_outcome("algorithms", 1)])
    stronger = await fake_catalog.add(db_session, "Заключительный этап", [skill_outcome("algorithms", 3)])
    await client.post("/api/profile/achievements", json={"opportunity_id": str(weaker.id), "result": "participant"})
    top = await client.post(
        "/api/profile/achievements", json={"opportunity_id": str(stronger.id), "result": "participant"}
    )
    assert await profile.get_skill_levels(db_session, user_id) == {"algorithms": 3}

    response = await client.delete(f"/api/profile/achievements/{top.json()['id']}")

    assert response.status_code == 204
    # The level falls back to what the remaining achievement proves, not to zero.
    assert await profile.get_skill_levels(db_session, user_id) == {"algorithms": 1}
    assert len((await client.get("/api/profile/achievements")).json()) == 1


async def test_achievement_of_another_person_cannot_be_removed(client: Client) -> None:
    await register(client, "masha@example.com")
    created = await client.post("/api/profile/achievements", json={"title": "Хакатон", "result": "winner"})
    await register(client, "petya@example.com")

    response = await client.delete(f"/api/profile/achievements/{created.json()['id']}")

    assert response.status_code == 404


async def test_achievement_earned_by_a_step_cannot_be_removed(client: Client, db_session: AsyncSession) -> None:
    user_id = await register(client)
    step_id = await seed_step(db_session, user_id)
    await profile.record_step_result(
        db_session, user_id, step_id=step_id, title="Курс по Python", result=profile.AchievementResult.PARTICIPANT
    )
    await db_session.commit()
    (achievement,) = (await client.get("/api/profile/achievements")).json()
    assert achievement["step_id"] == str(step_id)

    response = await client.delete(f"/api/profile/achievements/{achievement['id']}")

    assert response.status_code == 404
    assert len(await profile.get_achievements(db_session, user_id)) == 1


# Exam scores


async def test_trial_predicted_and_final_scores_are_kept_apart(client: Client, db_session: AsyncSession) -> None:
    user_id = await register(client)

    for kind, score in (("trial", 70), ("predicted", 85), ("final", 78)):
        response = await client.post("/api/profile/exam-scores", json={"subject": "Math", "score": score, "kind": kind})
        assert response.status_code == 201

    scores = await profile.get_exam_scores(db_session, user_id)
    assert {(s.subject, s.kind.value, s.score) for s in scores} == {
        ("math", "trial", 70),
        ("math", "predicted", 85),
        ("math", "final", 78),
    }


async def test_a_new_forecast_replaces_the_forecast_and_leaves_the_fact(client: Client) -> None:
    await register(client)
    await client.post("/api/profile/exam-scores", json={"subject": "math", "score": 78, "kind": "final"})
    await client.post("/api/profile/exam-scores", json={"subject": "math", "score": 80, "kind": "predicted"})

    await client.post("/api/profile/exam-scores", json={"subject": "math", "score": 90, "kind": "predicted"})

    listed = {(s["kind"], s["score"]) for s in (await client.get("/api/profile/exam-scores")).json()}
    assert listed == {("final", 78), ("predicted", 90)}


async def test_trial_scores_accumulate(client: Client) -> None:
    await register(client)

    for score, day in ((60, "2026-10-01"), (72, "2026-11-01")):
        await client.post(
            "/api/profile/exam-scores",
            json={"subject": "informatics", "score": score, "kind": "trial", "taken_on": day},
        )

    assert [s["score"] for s in (await client.get("/api/profile/exam-scores")).json()] == [60, 72]


async def test_exam_score_outside_the_scale_is_rejected(client: Client) -> None:
    await register(client)

    response = await client.post("/api/profile/exam-scores", json={"subject": "math", "score": 101, "kind": "final"})

    assert response.status_code == 422
    assert response.json()["code"] == "invalid_exam_score"


async def test_a_fact_cannot_be_dated_in_the_future_but_a_forecast_can(client: Client) -> None:
    await register(client)
    future = date(TODAY.year + 1, 6, 1).isoformat()

    fact = await client.post(
        "/api/profile/exam-scores", json={"subject": "math", "score": 80, "kind": "final", "taken_on": future}
    )
    forecast = await client.post(
        "/api/profile/exam-scores",
        json={"subject": "math", "score": 80, "kind": "predicted", "taken_on": future},
    )

    assert fact.status_code == 422
    assert forecast.status_code == 201


async def test_exam_score_can_be_removed_only_by_its_owner(client: Client) -> None:
    await register(client, "masha@example.com")
    created = await client.post("/api/profile/exam-scores", json={"subject": "math", "score": 80, "kind": "final"})
    score_id = created.json()["id"]
    await register(client, "petya@example.com")
    assert (await client.delete(f"/api/profile/exam-scores/{score_id}")).status_code == 404

    client.cookies.clear()
    await client.post("/api/accounts/login", json={"email": "masha@example.com", "password": "correct horse battery"})

    assert (await client.delete(f"/api/profile/exam-scores/{score_id}")).status_code == 204
    assert (await client.get("/api/profile/exam-scores")).json() == []


async def test_new_exam_score_is_reported_as_an_event(client: Client, db_session: AsyncSession) -> None:
    await register(client)

    await client.post("/api/profile/exam-scores", json={"subject": "math", "score": 80, "kind": "final"})

    (event,) = await events_of(db_session, "exam_score_changed")
    assert event.payload == {"subject": "math", "kind": "final", "score": 80}


# Yes/no answers about skills


async def test_yes_answer_sets_the_asked_level(client: Client, db_session: AsyncSession) -> None:
    user_id = await register(client)
    await add_skill(db_session)

    response = await client.post(
        "/api/profile/skills/answers", json={"skill_code": "python", "min_level": 2, "answer": True}
    )

    assert response.status_code == 200
    assert response.json() == {
        "code": "python", "name": "Python", "domain": "programming", "level": 2, "source": "answer"
    }  # fmt: skip
    assert await profile.get_skill_levels(db_session, user_id) == {"python": 2}


async def test_no_answer_makes_the_skill_a_known_zero(client: Client, db_session: AsyncSession) -> None:
    user_id = await register(client)
    await add_skill(db_session)

    response = await client.post(
        "/api/profile/skills/answers", json={"skill_code": "python", "min_level": 1, "answer": False}
    )

    assert response.json()["level"] == 0
    assert await profile.get_skill_levels(db_session, user_id) == {"python": 0}


async def test_answer_about_unknown_skill_is_not_found(client: Client) -> None:
    await register(client)

    response = await client.post(
        "/api/profile/skills/answers", json={"skill_code": "cobol", "min_level": 1, "answer": True}
    )

    assert response.status_code == 404
    assert response.json()["code"] == "skill_not_found"


async def test_answer_with_level_off_the_scale_is_rejected(client: Client, db_session: AsyncSession) -> None:
    await register(client)
    await add_skill(db_session)

    response = await client.post(
        "/api/profile/skills/answers", json={"skill_code": "python", "min_level": 4, "answer": True}
    )

    assert response.status_code == 422


# Feed reactions


async def test_reaction_is_saved_and_can_be_changed(
    client: Client, db_session: AsyncSession, fake_catalog: FakeCatalog
) -> None:
    user_id = await register(client)
    opportunity = await fake_catalog.add(db_session)

    first = await client.put(f"/api/profile/reactions/{opportunity.id}", json={"reaction": "like"})
    second = await client.put(f"/api/profile/reactions/{opportunity.id}", json={"reaction": "dislike"})

    assert (first.status_code, second.status_code) == (200, 200)
    assert await profile.get_feed_reactions(db_session, user_id) == {opportunity.id: profile.Reaction.DISLIKE}
    assert (await client.get("/api/profile/reactions")).json() == [
        {"opportunity_id": str(opportunity.id), "reaction": "dislike"}
    ]


async def test_reaction_can_be_withdrawn(client: Client, db_session: AsyncSession, fake_catalog: FakeCatalog) -> None:
    user_id = await register(client)
    opportunity = await fake_catalog.add(db_session)
    await client.put(f"/api/profile/reactions/{opportunity.id}", json={"reaction": "like"})

    response = await client.delete(f"/api/profile/reactions/{opportunity.id}")

    assert response.status_code == 204
    assert await profile.get_feed_reactions(db_session, user_id) == {}


async def test_reaction_to_unknown_opportunity_is_not_found(client: Client, fake_catalog: FakeCatalog) -> None:
    await register(client)

    response = await client.put(f"/api/profile/reactions/{uuid.uuid4()}", json={"reaction": "like"})

    assert response.status_code == 404


async def test_reactions_of_different_people_do_not_mix(
    client: Client, db_session: AsyncSession, fake_catalog: FakeCatalog
) -> None:
    opportunity = await fake_catalog.add(db_session)
    masha = await register(client, "masha@example.com")
    await client.put(f"/api/profile/reactions/{opportunity.id}", json={"reaction": "like"})
    petya = await register(client, "petya@example.com")
    await client.put(f"/api/profile/reactions/{opportunity.id}", json={"reaction": "dislike"})

    assert await profile.get_feed_reactions(db_session, masha) == {opportunity.id: profile.Reaction.LIKE}
    assert await profile.get_feed_reactions(db_session, petya) == {opportunity.id: profile.Reaction.DISLIKE}


async def seed_step(session: AsyncSession, user_id: uuid.UUID) -> uuid.UUID:
    """A real step row: achievements earned by a step point at it."""
    from tests.accompaniment.fakes import FakePlanning  # noqa: PLC0415

    step = await FakePlanning().add_step(session, user_id, "Курс по Python")
    return step.id


async def test_exam_subject_must_be_a_catalog_code(client: Client) -> None:
    await register(client)

    unknown = await client.post(
        "/api/profile/exam-scores", json={"subject": "астрология", "score": 80, "kind": "final"}
    )
    internal = await client.post(
        "/api/profile/exam-scores", json={"subject": "internal:Math", "score": 80, "kind": "final"}
    )

    assert unknown.status_code == 422
    assert unknown.json()["code"] == "unknown_subject"
    assert internal.status_code == 201
    # A university's own test is kept apart from the EGE score in the same subject.
    assert internal.json()["subject"] == "internal:math"


async def test_achievement_from_the_real_catalog_brings_its_skills(client: Client, db_session: AsyncSession) -> None:
    """The same flow against the catalog itself, on its hand-verified data set, without a stand-in."""
    user_id = await register(client)
    await catalog.load_fixture_catalog(db_session)
    await db_session.commit()
    found = await catalog.search_opportunities(db_session, catalog.OpportunityFilter(), limit=200)
    opportunity = next(
        item for item in found if any(outcome.type is catalog.OutcomeType.SKILL for outcome in item.outcomes)
    )

    response = await client.post(
        "/api/profile/achievements", json={"opportunity_id": str(opportunity.id), "result": "winner"}
    )
    reaction = await client.put(f"/api/profile/reactions/{opportunity.id}", json={"reaction": "like"})

    assert response.status_code == 201
    assert response.json()["title"] == opportunity.title
    expected = {
        outcome.skill_code
        for outcome in opportunity.outcomes
        if outcome.type is catalog.OutcomeType.SKILL and outcome.skill_code
    }
    assert set(await profile.get_skill_levels(db_session, user_id)) == expected
    assert reaction.status_code == 200
