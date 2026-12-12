"""Hours a person tells the agent arrive as a ``time_changed`` event and end up in the profile."""

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from tests.accompaniment.fakes import FakePlanning
from tests.profile.fakes import Client, register
from tnavigator.modules.accompaniment import interface as accompaniment
from tnavigator.modules.accompaniment.application import events, replanning
from tnavigator.modules.accompaniment.infrastructure.models import EventModel
from tnavigator.modules.profile import interface as profile

NOW = datetime.now(UTC)
ANSWERS = {
    "track": "school",
    "grade": 10,
    "region": "Москва",
    "hours_per_week": 8,
    "paid_prep": False,
    "paid_tuition": False,
}


async def told_the_agent(session: AsyncSession, user_id: uuid.UUID | None, payload: dict[str, Any]) -> uuid.UUID:
    event_id = await accompaniment.record_event(
        session,
        type=accompaniment.EventType.TIME_CHANGED,
        origin=accompaniment.EventOrigin.USER,
        user_id=user_id,
        payload=payload,
    )
    await session.commit()
    return event_id


async def handle(session: AsyncSession, event_id: uuid.UUID) -> None:
    """The rebuild's reaction to one event, as the worker runs it."""
    event = await events.get_event(session, event_id)
    assert event is not None
    await replanning.rebuild_affected_plans(session, event)
    await session.commit()


async def hours_of(session: AsyncSession, user_id: uuid.UUID) -> int:
    await session.rollback()
    stored = await profile.get_profile(session, user_id)
    assert stored is not None
    return stored.hours_per_week


async def test_hours_told_to_the_agent_are_written_to_the_profile_without_a_second_event(
    client: Client, db_session: AsyncSession, fake_planning: FakePlanning
) -> None:
    user_id = await register(client)
    await client.put("/api/profile", json=ANSWERS)
    event_id = await told_the_agent(db_session, user_id, {"hours_per_week": 4})

    await handle(db_session, event_id)
    await handle(db_session, event_id)  # a repeated delivery changes nothing

    assert await hours_of(db_session, user_id) == 4
    # No echo: the profile does not report the change it was just told about, so nothing loops.
    assert [event.id for event in (await db_session.scalars(select(EventModel))).all()] == [event_id]


async def test_event_from_the_profile_form_is_not_applied_again(
    client: Client, db_session: AsyncSession, fake_planning: FakePlanning
) -> None:
    user_id = await register(client)
    await client.put("/api/profile", json=ANSWERS)
    await client.patch("/api/profile", json={"hours_per_week": 6})
    (event,) = (await db_session.scalars(select(EventModel))).all()
    assert event.payload == {"hours_per_week": {"old": 8, "new": 6}}

    await handle(db_session, event.id)

    assert await hours_of(db_session, user_id) == 6
    assert len((await db_session.scalars(select(EventModel))).all()) == 1


async def test_unrealistic_hours_are_skipped_and_the_event_is_still_handled(
    client: Client, db_session: AsyncSession, fake_planning: FakePlanning
) -> None:
    user_id = await register(client)
    await client.put("/api/profile", json=ANSWERS)
    event_id = await told_the_agent(db_session, user_id, {"hours_per_week": 500})

    assert await events.process_event(db_session, event_id, NOW) is True
    await handle(db_session, event_id)

    assert await hours_of(db_session, user_id) == 8


async def test_hours_of_a_person_without_a_profile_or_of_nobody_are_skipped(
    client: Client, db_session: AsyncSession, fake_planning: FakePlanning
) -> None:
    user_id = await register(client)
    without_profile = await told_the_agent(db_session, user_id, {"hours_per_week": 4})
    nobody = await told_the_agent(db_session, None, {"hours_per_week": 4})
    not_a_number = await told_the_agent(db_session, user_id, {"hours_per_week": True})

    for event_id in (without_profile, nobody, not_a_number):
        await handle(db_session, event_id)

    assert await profile.get_profile(db_session, user_id) is None


async def test_other_events_with_hours_in_the_payload_do_not_touch_the_profile(
    client: Client, db_session: AsyncSession, fake_planning: FakePlanning
) -> None:
    user_id = await register(client)
    await client.put("/api/profile", json=ANSWERS)
    event_id = await accompaniment.record_event(
        db_session,
        type="step_result",
        origin=accompaniment.EventOrigin.USER,
        user_id=user_id,
        payload={"hours_per_week": 4},
    )
    await db_session.commit()

    await handle(db_session, event_id)

    assert await hours_of(db_session, user_id) == 8
