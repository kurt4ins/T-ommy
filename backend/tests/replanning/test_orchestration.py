"""An event is turned into rebuilt plans, impact rows and notices, once."""

import uuid
from datetime import UTC, date, datetime
from typing import Any

import pytest
from sqlalchemy import select, update
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncSession

from tests.planning.conftest import Client, Neighbours, sign_in_as_someone_else
from tests.planning.world import uid
from tests.replanning.conftest import (
    Chat,
    accepted_plan,
    impacts,
    mark,
    notices,
    plan_versions,
    process,
    process_pending,
)
from tnavigator.db import session_scope
from tnavigator.modules.accompaniment.application import events, replanning
from tnavigator.modules.accompaniment.infrastructure.models import EventModel
from tnavigator.modules.agent import interface as agent
from tnavigator.modules.catalog import interface as catalog
from tnavigator.modules.planning import interface as planning
from tnavigator.modules.planning.infrastructure.models import StepModel

NOW = datetime.now(UTC)


async def record(neighbours: Neighbours, session: AsyncSession, **fields: Any) -> uuid.UUID:
    event_id = await neighbours.events.record_event(session, **{"origin": "crawler", **fields})
    await session.commit()
    return event_id


async def another_person(client: Client, neighbours: Neighbours, email: str = "petya@example.com") -> uuid.UUID:
    """The same browser, another tenth-grader with as much time as Masha has."""
    user_id = await sign_in_as_someone_else(client, neighbours, email)
    neighbours.profile.onboard(user_id, hours=14)
    return user_id


async def moved_course(neighbours: Neighbours, session: AsyncSession, **fields: Any) -> uuid.UUID:
    """The crawler saw a new deadline of the maths course."""
    neighbours.catalog.change("course_math", deadline_on=date(2027, 5, 10))
    return await record(
        neighbours,
        session,
        type="deadline_moved",
        opportunity_id=uid("course_math"),
        payload={"title": "Курс по математике", "url": "https://example.org/course_math"},
        **fields,
    )


# --- catalog events ------------------------------------------------------------------------------------


async def test_moved_deadline_is_applied_to_every_plan_that_uses_the_record(
    client: Client, schoolgirl: uuid.UUID, neighbours: Neighbours, db_session: AsyncSession
) -> None:
    masha_plan, _ = await accepted_plan(client, db_session)
    petya = await another_person(client, neighbours)
    petya_plan, _ = await accepted_plan(client, db_session)
    olya = await another_person(client, neighbours, "olya@example.com")  # has no plan at all
    event_id = await moved_course(neighbours, db_session)

    assert await process(event_id) is True

    found = await impacts(db_session)
    assert {(i.plan_id, i.resolution) for i in found} == {(masha_plan, "auto_applied"), (petya_plan, "auto_applied")}
    for impact in found:
        version = await planning.get_version(db_session, impact.plan_version_id or uuid.uuid4())
        assert version is not None
        assert (version.status, version.trigger_event_id) == (planning.PlanVersionStatus.ACCEPTED, event_id)
        assert version.diff is not None
        assert version.diff["reason"] == "Сдвинулся срок: Курс по математике"
        assert version.diff["source_url"] == "https://example.org/course_math"
    assert sorted(str(n.user_id) for n in await notices(db_session)) == sorted([str(schoolgirl), str(petya)])
    assert olya not in {n.user_id for n in await notices(db_session)}


async def test_changed_rules_that_change_the_route_wait_for_the_person(
    client: Client, schoolgirl: uuid.UUID, neighbours: Neighbours, db_session: AsyncSession
) -> None:
    plan_id, _ = await accepted_plan(client, db_session, "olympiads")
    # The olympiad is closed for new participants: the route through it has to change.
    neighbours.catalog.change("olymp_itmo", status=catalog.OpportunityStatus.ARCHIVED)
    event_id = await record(
        neighbours,
        db_session,
        type="rule_changed",
        opportunity_id=uid("olymp_itmo"),
        payload={"title": "Олимпиада ИТМО", "changes": {"status": {"old": "published", "new": "archived"}}},
    )

    await process(event_id)

    (impact,) = await impacts(db_session)
    assert (impact.plan_id, impact.resolution) == (plan_id, "proposed")
    assert await plan_versions(client) == {1: "accepted", 2: "proposed"}
    plan = (await client.get("/api/planning/plan")).json()
    assert plan["accepted"]["number"] == 1
    assert [v["id"] for v in plan["proposed"]] == [str(impact.plan_version_id)]
    assert plan["proposed"][0]["based_on_number"] == 1
    assert [n.user_id for n in await notices(db_session)] == [schoolgirl]


async def test_event_about_a_record_nobody_uses_touches_nothing(
    client: Client, schoolgirl: uuid.UUID, neighbours: Neighbours, db_session: AsyncSession
) -> None:
    await accepted_plan(client, db_session, "exams")
    event_id = await record(neighbours, db_session, type="rule_changed", opportunity_id=uid("meetup"))

    await process(event_id)

    assert await impacts(db_session) == []
    assert await notices(db_session) == []
    assert await plan_versions(client) == {1: "accepted"}


async def test_change_that_leaves_the_plan_as_it_is_is_recorded_as_no_change(
    client: Client, schoolgirl: uuid.UUID, neighbours: Neighbours, db_session: AsyncSession
) -> None:
    plan_id, _ = await accepted_plan(client, db_session)
    # The record changed in a way the plan does not depend on.
    event_id = await record(neighbours, db_session, type="rule_changed", opportunity_id=uid("course_math"))

    await process(event_id)

    (impact,) = await impacts(db_session)
    assert (impact.plan_id, impact.resolution, impact.plan_version_id) == (plan_id, "no_change", None)
    assert await plan_versions(client) == {1: "accepted"}


# --- events about one person ---------------------------------------------------------------------------


async def test_failed_step_marked_on_the_site_leads_to_a_proposal_that_keeps_what_is_done(
    client: Client, schoolgirl: uuid.UUID, db_session: AsyncSession
) -> None:
    plan_id, steps = await accepted_plan(client, db_session, "olympiads")
    await mark(client, steps["course_algorithms"], "done")
    await process_pending(db_session)
    await mark(client, steps["olymp_vp_qualifying"], "failed")

    (event_id,) = await process_pending(db_session)

    by_event = {i.event_id: i for i in await impacts(db_session)}
    assert by_event[event_id].resolution == "proposed"
    version = await planning.get_version(db_session, by_event[event_id].plan_version_id or uuid.uuid4())
    assert version is not None
    assert version.plan_id == plan_id
    assert version.metrics is not None
    assert version.metrics["preserved_progress"]["share"] == 1.0
    assert {s.title: s.status.value for s in version.steps}["course_algorithms"] == "done"
    assert version.diff is not None
    assert version.diff["reason"] == "Ты отметил результат шага"


async def test_finished_step_that_changes_nothing_sends_no_notice(
    client: Client, schoolgirl: uuid.UUID, db_session: AsyncSession
) -> None:
    _, steps = await accepted_plan(client, db_session, "exams")
    await mark(client, steps["course_russian"], "done")

    await process_pending(db_session)

    assert [i.resolution for i in await impacts(db_session)] == ["no_change"]
    assert await notices(db_session) == []
    assert await plan_versions(client) == {1: "accepted"}


async def test_personal_event_never_touches_other_peoples_plans(
    client: Client, schoolgirl: uuid.UUID, neighbours: Neighbours, db_session: AsyncSession
) -> None:
    masha_plan, _ = await accepted_plan(client, db_session)
    await another_person(client, neighbours)
    await accepted_plan(client, db_session)
    # Masha's own event names a course both of them have in their plans.
    event_id = await moved_course(neighbours, db_session, origin="staff", user_id=schoolgirl)

    await process(event_id)

    assert [(i.plan_id, i.resolution) for i in await impacts(db_session)] == [(masha_plan, "auto_applied")]


async def test_removed_variant_is_followed_by_a_proposal_without_its_steps(
    client: Client, schoolgirl: uuid.UUID, db_session: AsyncSession
) -> None:
    await accepted_plan(client, db_session, "olympiads")
    goal = (await client.get("/api/planning/goal")).json()
    itmo_ai = next(v for v in goal["variants"] if v["program_id"] == str(uid("itmo_ai")))

    assert (await client.delete(f"/api/planning/goal/variants/{itmo_ai['id']}")).status_code == 200
    (event_id,) = await process_pending(db_session)

    (impact,) = await impacts(db_session)
    assert (impact.event_id, impact.resolution) == (event_id, "proposed")
    version = await planning.get_version(db_session, impact.plan_version_id or uuid.uuid4())
    assert version is not None
    assert "olymp_itmo" not in {s.title for s in version.steps}


async def test_missed_deadline_of_a_step_is_followed_by_a_rebuild(
    client: Client, schoolgirl: uuid.UUID, neighbours: Neighbours, db_session: AsyncSession, set_today: Any
) -> None:
    plan_id, steps = await accepted_plan(client, db_session, "olympiads")
    step = steps["olymp_vp_qualifying"]
    set_today(date(2027, 1, 22))  # the qualifying round closed on 20 January and nobody marked it
    event_id = await record(
        neighbours,
        db_session,
        type="deadline_missed",
        origin="system",
        user_id=schoolgirl,
        step_id=uuid.UUID(step["id"]),
        opportunity_id=uid("olymp_vp_qualifying"),
        payload={"deadline_on": "2027-01-20", "title": "olymp_vp_qualifying"},
    )

    await process(event_id)

    (impact,) = await impacts(db_session)
    assert impact.plan_id == plan_id
    assert impact.resolution == "proposed"
    version = await planning.get_version(db_session, impact.plan_version_id or uuid.uuid4())
    assert version is not None
    assert "olymp_vp_qualifying" not in {s.title for s in version.steps if s.status.value == "planned"}


# --- once and only once --------------------------------------------------------------------------------


async def test_event_delivered_twice_builds_one_version_and_one_notice(
    client: Client, schoolgirl: uuid.UUID, neighbours: Neighbours, db_session: AsyncSession
) -> None:
    await accepted_plan(client, db_session)
    event_id = await moved_course(neighbours, db_session)

    assert await process(event_id) is True
    assert await process(event_id) is False

    assert len(await impacts(db_session)) == 1
    assert len(await notices(db_session)) == 1
    assert await plan_versions(client) == {1: "superseded", 2: "accepted"}


async def test_rebuild_asked_twice_for_one_event_skips_the_plan_it_has_already_handled(
    client: Client, schoolgirl: uuid.UUID, neighbours: Neighbours, db_session: AsyncSession
) -> None:
    await accepted_plan(client, db_session)
    event_id = await moved_course(neighbours, db_session)
    event = await events.get_event(db_session, event_id)
    assert event is not None

    for _ in range(2):
        async with session_scope() as session:
            await replanning.rebuild_affected_plans(session, event)

    assert len(await impacts(db_session)) == 1
    assert await plan_versions(client) == {1: "superseded", 2: "accepted"}


async def test_two_events_about_the_same_change_leave_one_proposal(
    client: Client, schoolgirl: uuid.UUID, neighbours: Neighbours, db_session: AsyncSession
) -> None:
    await accepted_plan(client, db_session, "olympiads")
    neighbours.catalog.change("olymp_itmo", status=catalog.OpportunityStatus.ARCHIVED)
    first = await record(neighbours, db_session, type="rule_changed", opportunity_id=uid("olymp_itmo"))
    second = await record(neighbours, db_session, type="rule_changed", opportunity_id=uid("olymp_itmo"))

    await process(first)
    await process(second)

    found = await impacts(db_session)
    assert [(i.event_id, i.resolution) for i in found] == [(first, "proposed"), (second, "proposed")]
    assert found[0].plan_version_id == found[1].plan_version_id
    assert await plan_versions(client) == {1: "accepted", 2: "proposed"}


# --- when the rebuild does not work out ------------------------------------------------------------------


async def test_rebuild_that_does_not_pass_the_check_keeps_the_accepted_plan_and_says_so(
    client: Client,
    schoolgirl: uuid.UUID,
    neighbours: Neighbours,
    db_session: AsyncSession,
    telegram_chat: Chat,
) -> None:
    plan_id, _ = await accepted_plan(client, db_session)
    gateway = await telegram_chat()
    # Everything is already started, so the code may not take a step out to make the plan lighter,
    # and four hours a week are not enough for this plan, whatever the order of the steps.
    await db_session.execute(update(StepModel).values(status="in_progress"))
    await db_session.commit()
    event_id = await record(
        neighbours,
        db_session,
        type="time_changed",
        origin="user",
        user_id=schoolgirl,
        payload={"hours_per_week": 4},
    )

    await process(event_id)

    (impact,) = await impacts(db_session)
    assert (impact.resolution, impact.plan_version_id) == ("no_change", None)
    assert await plan_versions(client) == {1: "accepted"}
    note = (await db_session.get_one(EventModel, event_id)).payload["replan"][str(plan_id)]
    assert note["outcome"] == "invalid"
    assert {error["code"] for error in note["errors"]} == {"week_overload"}
    assert gateway.texts == [
        "Изменилось время, которое у тебя есть в неделю. Перестроить план автоматически не получилось, "
        "поэтому действует прежняя версия. Открой план на сайте, чтобы решить, что делать дальше."
    ]


async def test_plan_of_a_person_without_a_profile_is_left_alone_with_the_reason(
    client: Client, schoolgirl: uuid.UUID, neighbours: Neighbours, db_session: AsyncSession
) -> None:
    plan_id, _ = await accepted_plan(client, db_session)
    del neighbours.profile.answers[schoolgirl]  # not enough is known about the person to plan for them
    event_id = await moved_course(neighbours, db_session)

    assert await process(event_id) is True

    (impact,) = await impacts(db_session)
    assert (impact.resolution, impact.plan_version_id) == ("no_change", None)
    note = (await db_session.get_one(EventModel, event_id)).payload["replan"][str(plan_id)]
    assert [error["code"] for error in note["errors"]] == ["profile_required"]
    assert await plan_versions(client) == {1: "accepted"}


async def test_one_broken_plan_does_not_hold_back_the_others(
    client: Client,
    schoolgirl: uuid.UUID,
    neighbours: Neighbours,
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    masha_plan, _ = await accepted_plan(client, db_session)
    await another_person(client, neighbours)
    petya_plan, _ = await accepted_plan(client, db_session)
    real_replan = planning.replan

    async def replan(session: AsyncSession, plan_id: uuid.UUID, *args: Any, **kwargs: Any) -> planning.ReplanOutcome:
        if plan_id == masha_plan:
            raise RuntimeError("a bug in the rebuild of this very plan")
        return await real_replan(session, plan_id, *args, **kwargs)

    monkeypatch.setattr(planning, "replan", replan)
    event_id = await moved_course(neighbours, db_session)

    assert await process(event_id) is True

    assert {(i.plan_id, i.resolution) for i in await impacts(db_session)} == {
        (masha_plan, "no_change"),
        (petya_plan, "auto_applied"),
    }
    event = await db_session.get_one(EventModel, event_id)
    assert event.payload["replan"] == {str(masha_plan): {"outcome": "error", "errors": []}}
    assert event.processed_at is not None


async def test_database_trouble_leaves_the_event_for_a_retry_with_nothing_written(
    client: Client,
    schoolgirl: uuid.UUID,
    neighbours: Neighbours,
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await accepted_plan(client, db_session)
    event_id = await moved_course(neighbours, db_session)

    async def unreachable(*_: Any, **__: Any) -> planning.ReplanOutcome:
        raise OperationalError("SELECT 1", {}, ConnectionError("the database went away"))

    with monkeypatch.context() as patched:
        patched.setattr(planning, "replan", unreachable)
        with pytest.raises(OperationalError):
            async with session_scope() as session:
                await events.process_event(session, event_id, NOW)

    assert await impacts(db_session) == []
    assert await notices(db_session) == []
    assert (await db_session.get_one(EventModel, event_id)).processed_at is None
    # The retry, with the database back, does the whole job.
    assert await process(event_id) is True
    assert [i.resolution for i in await impacts(db_session)] == ["auto_applied"]


# --- the hook for the agent's explanation ----------------------------------------------------------------


async def test_agent_is_asked_to_explain_a_rebuilt_version(
    client: Client,
    schoolgirl: uuid.UUID,
    neighbours: Neighbours,
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await accepted_plan(client, db_session)
    goal_id = uuid.UUID((await client.get("/api/planning/goal")).json()["id"])
    asked: list[dict[str, Any]] = []

    async def start_run(session: AsyncSession, **kwargs: Any) -> uuid.UUID:
        asked.append(kwargs)
        return uuid.uuid4()

    monkeypatch.setattr(agent, "start_run", start_run)
    event_id = await moved_course(neighbours, db_session)

    await process(event_id)

    assert asked == [
        {"user_id": schoolgirl, "trigger": agent.RunTrigger.REPLAN, "goal_id": goal_id, "trigger_event_id": event_id}
    ]


async def test_agent_is_not_asked_when_the_plan_did_not_change(
    client: Client,
    schoolgirl: uuid.UUID,
    neighbours: Neighbours,
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await accepted_plan(client, db_session)
    asked: list[dict[str, Any]] = []

    async def start_run(session: AsyncSession, **kwargs: Any) -> uuid.UUID:
        asked.append(kwargs)
        return uuid.uuid4()

    monkeypatch.setattr(agent, "start_run", start_run)

    await process(await record(neighbours, db_session, type="rule_changed", opportunity_id=uid("course_math")))

    assert asked == []


async def test_failing_agent_does_not_undo_the_rebuild(
    client: Client,
    schoolgirl: uuid.UUID,
    neighbours: Neighbours,
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await accepted_plan(client, db_session)

    async def start_run(session: AsyncSession, **kwargs: Any) -> uuid.UUID:
        # Whatever the agent wrote before failing must not stay behind.
        session.add(EventModel(type="left_by_agent", origin="system", payload={}))
        await session.flush()
        raise RuntimeError("the model is not available")

    monkeypatch.setattr(agent, "start_run", start_run)
    event_id = await moved_course(neighbours, db_session)

    assert await process(event_id) is True

    assert [i.resolution for i in await impacts(db_session)] == ["auto_applied"]
    assert await plan_versions(client) == {1: "superseded", 2: "accepted"}
    assert list(await db_session.scalars(select(EventModel.type).where(EventModel.type == "left_by_agent"))) == []


# --- what the person sees ---------------------------------------------------------------------------------


async def test_person_is_told_in_telegram_what_the_rebuild_did(
    client: Client,
    schoolgirl: uuid.UUID,
    neighbours: Neighbours,
    db_session: AsyncSession,
    telegram_chat: Chat,
) -> None:
    _, steps = await accepted_plan(client, db_session)
    gateway = await telegram_chat()

    await process(await moved_course(neighbours, db_session))
    await mark(client, steps["olymp_vp_qualifying"], "failed")
    await process_pending(db_session)

    assert gateway.texts == [
        "Сдвинулся срок: Курс по математике. Изменились только даты, поэтому план уже обновлён. "
        "Новые сроки смотри на сайте.",
        "Записан результат шага: olymp_vp_qualifying. Я пересобрал план с учётом этого, всё сделанное сохранено. "
        "Открой план на сайте: там видно, что изменится, и новую версию можно принять или отклонить.",
    ]


async def test_person_sees_on_the_site_what_happened_to_the_plan(
    client: Client, schoolgirl: uuid.UUID, neighbours: Neighbours, db_session: AsyncSession
) -> None:
    _, steps = await accepted_plan(client, db_session)
    moved = await moved_course(neighbours, db_session)
    await process(moved)
    await mark(client, steps["olymp_vp_qualifying"], "failed")
    (failed,) = await process_pending(db_session)

    response = await client.get("/api/accompaniment/changes")

    assert response.status_code == 200
    changes = response.json()
    assert [(c["event_id"], c["type"], c["outcome"], c["version_number"], c["version_status"]) for c in changes] == [
        (str(failed), "step_result", "proposed", 3, "proposed"),
        (str(moved), "deadline_moved", "auto_applied", 2, "accepted"),
    ]
    assert changes[0]["summary"] == "Записан результат шага: olymp_vp_qualifying"
    assert changes[1]["summary"] == "Сдвинулся срок: Курс по математике"
    assert changes[1]["source_url"] == "https://example.org/course_math"
    assert changes[1]["version_summary"].startswith("Сдвинулся срок: Курс по математике. ")


async def test_person_without_a_plan_has_no_changes(client: Client, schoolgirl: uuid.UUID) -> None:
    assert (await client.get("/api/accompaniment/changes")).json() == []


async def test_people_do_not_see_each_others_changes(
    client: Client, schoolgirl: uuid.UUID, neighbours: Neighbours, db_session: AsyncSession
) -> None:
    await accepted_plan(client, db_session)
    await process(await moved_course(neighbours, db_session, origin="staff", user_id=schoolgirl))
    await another_person(client, neighbours)
    await accepted_plan(client, db_session)

    assert (await client.get("/api/accompaniment/changes")).json() == []
