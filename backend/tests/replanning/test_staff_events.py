"""The hidden "create an event" button of the demo: staff record an event by hand and see what it did."""

import uuid
from datetime import date

from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from tests.planning.conftest import Client, Neighbours
from tests.planning.world import uid
from tests.replanning.conftest import accepted_plan, plan_versions
from tnavigator.modules.accompaniment.infrastructure import tasks
from tnavigator.modules.accounts.infrastructure.models import UserModel
from tnavigator.modules.planning.infrastructure.models import StepModel


async def make_staff(session: AsyncSession, user_id: uuid.UUID) -> None:
    await session.execute(update(UserModel).where(UserModel.id == user_id).values(is_staff=True))
    await session.commit()


async def run_queue() -> None:
    """What the scheduler does every minute: hands recorded events to the worker."""
    result = await (await tasks.dispatch_outbox.kiq()).wait_result(timeout=10)
    assert not result.is_err, result.error


async def test_event_created_by_hand_rebuilds_the_plan_and_shows_the_outcome(
    client: Client, schoolgirl: uuid.UUID, neighbours: Neighbours, db_session: AsyncSession
) -> None:
    plan_id, _ = await accepted_plan(client, db_session)
    await make_staff(db_session, schoolgirl)
    neighbours.catalog.change("course_math", deadline_on=date(2027, 5, 10))

    created = await client.post(
        "/api/accompaniment/events",
        json={
            "type": "deadline_moved",
            "opportunity_id": str(uid("course_math")),
            "payload": {"summary": "Курс по математике: запись до 10 мая"},
        },
    )
    assert created.status_code == 201, created.text
    assert (created.json()["origin"], created.json()["impacts"]) == ("staff", [])
    await run_queue()

    event = (await client.get(f"/api/accompaniment/events/{created.json()['id']}")).json()
    assert event["processed_at"] is not None
    (impact,) = event["impacts"]
    assert (impact["plan_id"], impact["resolution"], impact["outcome"]) == (
        str(plan_id),
        "auto_applied",
        "auto_applied",
    )
    accepted = (await client.get("/api/planning/plan")).json()["accepted"]
    assert (accepted["id"], accepted["number"]) == (impact["plan_version_id"], 2)
    assert accepted["diff"]["reason"] == "Сдвинулся срок: Курс по математике: запись до 10 мая"
    listed = (await client.get("/api/accompaniment/events", params={"limit": 1})).json()
    assert listed[0]["impacts"] == event["impacts"]


async def test_event_created_by_hand_for_one_person_shows_a_failed_rebuild(
    client: Client, schoolgirl: uuid.UUID, db_session: AsyncSession
) -> None:
    await accepted_plan(client, db_session)
    await make_staff(db_session, schoolgirl)
    # Started steps are never taken out by the code, so there is no lighter plan to propose.
    await db_session.execute(update(StepModel).values(status="in_progress"))
    await db_session.commit()

    created = await client.post(
        "/api/accompaniment/events",
        json={"type": "time_changed", "user_id": str(schoolgirl), "payload": {"hours_per_week": 4}},
    )
    await run_queue()

    event = (await client.get(f"/api/accompaniment/events/{created.json()['id']}")).json()
    assert [(i["resolution"], i["outcome"], i["plan_version_id"]) for i in event["impacts"]] == [
        ("no_change", "failed", None)
    ]
    assert await plan_versions(client) == {1: "accepted"}


async def test_one_event_is_closed_to_ordinary_users_and_unknown_is_not_found(
    client: Client, schoolgirl: uuid.UUID, db_session: AsyncSession
) -> None:
    assert (await client.get(f"/api/accompaniment/events/{uuid.uuid4()}")).status_code == 403
    await make_staff(db_session, schoolgirl)

    response = await client.get(f"/api/accompaniment/events/{uuid.uuid4()}")

    assert (response.status_code, response.json()["code"]) == (404, "event_not_found")
