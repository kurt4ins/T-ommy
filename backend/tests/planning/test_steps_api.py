"""Progress on steps over HTTP: what is saved, what is told to the profile and to accompaniment."""

import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from tests.planning.conftest import Client, Neighbours, accept, by_title, create_university_goal, propose
from tests.planning.world import uid
from tnavigator.modules.planning import interface as planning


async def accepted_plan(client: Client, strategy: str = "olympiads") -> dict[str, dict[str, Any]]:
    await create_university_goal(client)
    version = (await propose(client, strategies=[strategy]))["versions"][0]
    return by_title(await accept(client, version))


async def mark(client: Client, step: dict[str, Any], status: str, **body: Any) -> Any:
    return await client.post(f"/api/planning/steps/{step['id']}/status", json={"status": status, **body})


async def test_finished_step_is_saved_with_its_result(client: Client, schoolgirl: uuid.UUID) -> None:
    steps = await accepted_plan(client)

    response = await mark(
        client, steps["course_algorithms"], "done", result="participant", score=80, comment="ок", actual_hours=20
    )

    body = response.json()
    assert response.status_code == 200
    assert (body["status"], body["result"], body["result_score"], body["result_comment"]) == (
        "done", "participant", 80, "ок",
    )  # fmt: skip
    assert (body["actual_hours"], body["completed_at"]) == (20, "2026-12-14T09:00:00Z")
    assert (await client.get(f"/api/planning/steps/{body['id']}")).json() == body


async def test_finished_step_is_told_to_accompaniment_once(
    client: Client, schoolgirl: uuid.UUID, neighbours: Neighbours
) -> None:
    steps = await accepted_plan(client)
    step = steps["course_algorithms"]

    await mark(client, step, "in_progress")
    await mark(client, step, "done", result="participant")
    again = await mark(client, step, "done", result="participant")  # a second tap

    assert again.status_code == 200
    events = [
        (str(e["type"]), e["payload"]["previous_status"], e["payload"]["status"]) for e in neighbours.events.recorded
    ]
    assert events == [("step_result", "planned", "in_progress"), ("step_result", "in_progress", "done")]
    last = neighbours.events.recorded[-1]
    assert (last["user_id"], str(last["step_id"]), last["opportunity_id"]) == (
        schoolgirl, step["id"], uid("course_algorithms"),
    )  # fmt: skip
    assert last["payload"]["result"] == {"result": "participant"}


async def test_finished_step_adds_an_achievement_and_its_skills_to_the_profile(
    client: Client, schoolgirl: uuid.UUID, neighbours: Neighbours
) -> None:
    steps = await accepted_plan(client)

    await mark(client, steps["course_algorithms"], "done")
    await mark(client, steps["course_algorithms"], "done")

    assert len(neighbours.profile.recorded_steps) == 1
    recorded = neighbours.profile.recorded_steps[0]
    assert (recorded["user_id"], str(recorded["step_id"]), recorded["title"]) == (
        schoolgirl, steps["course_algorithms"]["id"], "course_algorithms",
    )  # fmt: skip
    assert (recorded["result"].value, recorded["skill_levels"]) == ("participant", {"algorithms": 2})
    assert recorded["opportunity_id"] == uid("course_algorithms")


async def test_step_that_only_started_adds_nothing_to_the_profile(
    client: Client, schoolgirl: uuid.UUID, neighbours: Neighbours
) -> None:
    steps = await accepted_plan(client)

    await mark(client, steps["course_algorithms"], "in_progress")

    assert neighbours.profile.recorded_steps == []


async def test_finished_step_cannot_be_taken_back(
    client: Client, schoolgirl: uuid.UUID, neighbours: Neighbours
) -> None:
    steps = await accepted_plan(client)
    await mark(client, steps["course_algorithms"], "done")

    response = await mark(client, steps["course_algorithms"], "planned")

    assert (response.status_code, response.json()["code"]) == (409, "step_already_done")
    assert (await client.get(f"/api/planning/steps/{steps['course_algorithms']['id']}")).json()["status"] == "done"
    assert len(neighbours.events.recorded) == 1


async def test_recorded_result_cannot_be_replaced(client: Client, schoolgirl: uuid.UUID) -> None:
    steps = await accepted_plan(client)
    await mark(client, steps["olymp_vp_qualifying"], "done", result="participant")

    response = await mark(client, steps["olymp_vp_qualifying"], "done", result="winner")

    assert (response.status_code, response.json()["code"]) == (409, "step_result_locked")
    step = (await client.get(f"/api/planning/steps/{steps['olymp_vp_qualifying']['id']}")).json()
    assert step["result"] == "participant"


async def test_result_can_be_added_to_a_step_finished_without_one(
    client: Client, schoolgirl: uuid.UUID, neighbours: Neighbours
) -> None:
    steps = await accepted_plan(client)
    await mark(client, steps["olymp_vp_qualifying"], "done")

    response = await mark(client, steps["olymp_vp_qualifying"], "done", result="prize_winner")

    assert response.json()["result"] == "prize_winner"
    assert len(neighbours.events.recorded) == 2


async def test_feedback_is_saved_without_an_event_and_reaches_the_profile(
    client: Client, schoolgirl: uuid.UUID, neighbours: Neighbours
) -> None:
    steps = await accepted_plan(client)
    await mark(client, steps["course_algorithms"], "done")

    response = await mark(client, steps["course_algorithms"], "done", feedback="hard", actual_hours=30)

    assert (response.json()["feedback"], response.json()["actual_hours"]) == ("hard", 30)
    assert len(neighbours.events.recorded) == 1
    assert neighbours.profile.feedback == [
        {
            "user_id": schoolgirl,
            "step_id": uuid.UUID(steps["course_algorithms"]["id"]),
            "feedback": "hard",
            "actual_hours": 30,
            "planned_hours": 24,
        }
    ]


async def test_feedback_on_a_step_that_is_not_done_does_not_touch_the_skills(
    client: Client, schoolgirl: uuid.UUID, neighbours: Neighbours
) -> None:
    steps = await accepted_plan(client)

    await mark(client, steps["course_algorithms"], "in_progress", feedback="easy")

    assert neighbours.profile.feedback == []


async def test_unknown_result_or_score_is_refused(client: Client, schoolgirl: uuid.UUID) -> None:
    steps = await accepted_plan(client)
    step = steps["course_algorithms"]

    unknown = await mark(client, step, "done", result="champion")
    too_much = await mark(client, step, "done", score=101)
    negative = await mark(client, step, "done", actual_hours=-1)

    assert [r.status_code for r in (unknown, too_much, negative)] == [422, 422, 422]
    assert unknown.json()["code"] == "step_result_invalid"
    assert (await client.get(f"/api/planning/steps/{step['id']}")).json()["status"] == "planned"


async def test_missing_step_is_not_found(client: Client, schoolgirl: uuid.UUID) -> None:
    assert (await client.get(f"/api/planning/steps/{uuid.uuid4()}")).status_code == 404
    assert (await client.post(f"/api/planning/steps/{uuid.uuid4()}/status", json={"status": "done"})).status_code == 404


# --- the same through the module's interface, the way the bot and accompaniment use it -------------------


async def test_interface_reports_whether_anything_changed_and_records_no_event(
    client: Client, schoolgirl: uuid.UUID, neighbours: Neighbours, db_session: AsyncSession
) -> None:
    steps = await accepted_plan(client)
    step_id = uuid.UUID(steps["course_algorithms"]["id"])

    first = await planning.set_step_status(db_session, step_id, planning.StepStatus.DONE)
    second = await planning.set_step_status(db_session, step_id, planning.StepStatus.DONE)
    feedback = await planning.set_step_status(
        db_session, step_id, planning.StepStatus.DONE, feedback=planning.StepFeedback.EASY
    )

    assert (first, second, feedback) == (True, False, False)
    assert neighbours.events.recorded == []
    assert len(neighbours.profile.recorded_steps) == 1


async def test_interface_gives_a_step_with_its_weeks_also_when_it_is_done(
    client: Client, schoolgirl: uuid.UUID, db_session: AsyncSession
) -> None:
    steps = await accepted_plan(client)
    final = steps["olymp_vp_final"]
    await mark(client, final, "done", result="winner")

    step = await planning.get_step(db_session, uuid.UUID(final["id"]))

    assert step is not None
    assert (step.status, step.title, step.opportunity_id) == (
        planning.StepStatus.DONE,
        "olymp_vp_final",
        uid("olymp_vp_final"),
    )
    assert (step.week_start.isoformat(), step.week_end.isoformat()) == (final["week_start"], final["week_end"])
    assert len(step.serves_variant_ids) == 2
    assert await planning.get_step(db_session, uuid.uuid4()) is None


async def test_step_of_a_version_that_was_not_accepted_comes_with_that_versions_weeks(
    client: Client, schoolgirl: uuid.UUID, db_session: AsyncSession
) -> None:
    await create_university_goal(client)
    exams, olympiads, _ = (await propose(client))["versions"]
    await accept(client, exams)
    final = by_title(olympiads)["olymp_vp_final"]

    step = await planning.get_step(db_session, uuid.UUID(final["id"]))

    assert step is not None
    assert step.week_start.isoformat() == final["week_start"]
    assert step.serves_variant_ids == ()
