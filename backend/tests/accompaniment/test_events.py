"""Events: recorded with an outbox row, dispatched to the queue, processed exactly once."""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from tests.accompaniment.fakes import FakeGateway, FakePlanning
from tests.profile.fakes import Client, FakeCatalog, register
from tnavigator.db import session_scope
from tnavigator.modules.accompaniment import interface as accompaniment
from tnavigator.modules.accompaniment.application import events
from tnavigator.modules.accompaniment.domain.events import InvalidEventTypeError
from tnavigator.modules.accompaniment.infrastructure import tasks
from tnavigator.modules.accompaniment.infrastructure.models import EventModel, NotificationModel, OutboxModel
from tnavigator.modules.accounts.infrastructure.models import UserModel

# Rows get their creation time from the database clock, so "now" must be the real one.
NOW = datetime.now(UTC)


class Queue:
    """Stands in for the task queue: remembers what the dispatcher handed over."""

    def __init__(self) -> None:
        self.sent: list[tuple[str, dict[str, Any]]] = []

    async def send(self, topic: str, payload: dict[str, Any]) -> None:
        self.sent.append((topic, payload))


async def record(session: AsyncSession, **fields: Any) -> uuid.UUID:
    event_id = await accompaniment.record_event(
        session,
        type=fields.pop("type", "demo"),
        origin=fields.pop("origin", accompaniment.EventOrigin.SYSTEM),
        **fields,
    )
    await session.commit()
    return event_id


async def test_event_is_written_together_with_an_outbox_row(client: Client, db_session: AsyncSession) -> None:
    user_id = await register(client)

    event_id = await record(
        db_session,
        type=accompaniment.EventType.TIME_CHANGED,
        origin=accompaniment.EventOrigin.USER,
        user_id=user_id,
        payload={"hours_per_week": 4},
    )

    event = await db_session.get_one(EventModel, event_id)
    assert (event.type, event.origin, event.user_id) == ("time_changed", "user", user_id)
    assert event.payload == {"hours_per_week": 4}
    assert event.processed_at is None
    (outbox,) = (await db_session.scalars(select(OutboxModel))).all()
    assert (outbox.topic, outbox.payload, outbox.dispatched_at) == ("event", {"event_id": str(event_id)}, None)


async def test_rolled_back_event_leaves_nothing_behind(db_session: AsyncSession) -> None:
    await accompaniment.record_event(db_session, type="demo", origin=accompaniment.EventOrigin.SYSTEM)
    await db_session.rollback()

    assert (await db_session.scalars(select(EventModel))).all() == []
    assert (await db_session.scalars(select(OutboxModel))).all() == []


async def test_event_type_must_be_an_identifier(db_session: AsyncSession) -> None:
    with pytest.raises(InvalidEventTypeError):
        await accompaniment.record_event(db_session, type="not a type", origin=accompaniment.EventOrigin.SYSTEM)


async def test_open_list_of_types_accepts_a_new_one(db_session: AsyncSession) -> None:
    event_id = await record(db_session, type="interest_added")

    assert (await db_session.get_one(EventModel, event_id)).type == "interest_added"


async def test_dispatch_hands_each_new_row_to_the_queue_once(db_session: AsyncSession) -> None:
    first = await record(db_session)
    second = await record(db_session)
    queue = Queue()

    assert await events.dispatch_outbox(db_session, queue.send, NOW) == 2
    await db_session.commit()
    assert await events.dispatch_outbox(db_session, queue.send, NOW + timedelta(seconds=30)) == 0

    assert {payload["event_id"] for _, payload in queue.sent} == {str(first), str(second)}
    assert all(topic == "event" for topic, _ in queue.sent)


async def test_failed_dispatch_keeps_the_row_for_the_next_attempt(db_session: AsyncSession) -> None:
    await record(db_session)

    async def broken(topic: str, payload: dict[str, Any]) -> None:
        raise ConnectionError("queue is down")

    with pytest.raises(ConnectionError):
        await events.dispatch_outbox(db_session, broken, NOW)
    await db_session.rollback()

    queue = Queue()
    assert await events.dispatch_outbox(db_session, queue.send, NOW) == 1


async def test_event_stuck_in_the_queue_is_dispatched_again(db_session: AsyncSession) -> None:
    event_id = await record(db_session)
    queue = Queue()
    await events.dispatch_outbox(db_session, queue.send, NOW)
    await db_session.commit()

    assert await events.dispatch_outbox(db_session, queue.send, NOW + timedelta(minutes=4)) == 0
    assert await events.dispatch_outbox(db_session, queue.send, NOW + timedelta(minutes=6)) == 1
    await db_session.commit()

    assert [payload["event_id"] for _, payload in queue.sent] == [str(event_id)] * 2


async def test_processed_event_is_not_dispatched_again(db_session: AsyncSession) -> None:
    event_id = await record(db_session)
    queue = Queue()
    await events.dispatch_outbox(db_session, queue.send, NOW)
    await events.process_event(db_session, event_id, NOW)
    await db_session.commit()

    assert await events.dispatch_outbox(db_session, queue.send, NOW + timedelta(hours=1)) == 0


async def test_event_unprocessed_for_a_day_is_given_up(db_session: AsyncSession) -> None:
    await record(db_session)
    queue = Queue()
    await events.dispatch_outbox(db_session, queue.send, NOW)
    await db_session.execute(update(OutboxModel).values(created_at=NOW - timedelta(days=2)))
    await db_session.commit()

    assert await events.dispatch_outbox(db_session, queue.send, NOW + timedelta(hours=1)) == 0


@pytest.fixture
def seen() -> Any:
    """A registered reaction to events, the way the rebuild of plans will plug in."""
    received: list[accompaniment.Event] = []

    async def handler(session: AsyncSession, event: accompaniment.Event) -> None:
        received.append(event)

    accompaniment.register_event_handler(handler)
    yield received
    events.unregister_event_handler(handler)


async def test_registered_handler_gets_the_event_once(
    db_session: AsyncSession, seen: list[accompaniment.Event]
) -> None:
    event_id = await record(db_session, type="rule_changed", payload={"summary": "новые правила"})

    assert await events.process_event(db_session, event_id, NOW) is True
    await db_session.commit()
    assert await events.process_event(db_session, event_id, NOW) is False

    assert [(event.id, event.type, event.payload) for event in seen] == [
        (event_id, "rule_changed", {"summary": "новые правила"})
    ]
    assert (await db_session.get_one(EventModel, event_id)).processed_at == NOW


async def test_unknown_event_is_not_processed(db_session: AsyncSession, seen: list[accompaniment.Event]) -> None:
    assert await events.process_event(db_session, uuid.uuid4(), NOW) is False
    assert seen == []


async def test_failed_handler_leaves_the_event_unprocessed_and_its_writes_undone(db_session: AsyncSession) -> None:
    event_id = await record(db_session)

    async def failing(session: AsyncSession, event: accompaniment.Event) -> None:
        await accompaniment.record_event(session, type="side_effect", origin=accompaniment.EventOrigin.SYSTEM)
        raise RuntimeError("rebuild failed")

    accompaniment.register_event_handler(failing)
    try:
        with pytest.raises(RuntimeError):
            async with session_scope() as session:
                await events.process_event(session, event_id, NOW)
    finally:
        events.unregister_event_handler(failing)

    assert (await db_session.get_one(EventModel, event_id)).processed_at is None
    assert [e.type for e in (await db_session.scalars(select(EventModel))).all()] == ["demo"]


async def test_recorded_event_travels_through_the_outbox_and_the_queue(
    db_session: AsyncSession, seen: list[accompaniment.Event], gateway: FakeGateway
) -> None:
    event_id = await record(db_session)

    dispatched = await (await tasks.dispatch_outbox.kiq()).wait_result(timeout=5)
    # The in-process queue runs the task it was handed; a second delivery of the same task is harmless.
    again = await (await tasks.process_event.kiq(str(event_id))).wait_result(timeout=5)

    assert dispatched.return_value == 1
    assert again.return_value is False
    assert [event.id for event in seen] == [event_id]
    await db_session.rollback()
    assert (await db_session.get_one(EventModel, event_id)).processed_at is not None


# Change notices


async def test_changed_conditions_queue_a_notice_for_everyone_whose_plan_is_touched(
    client: Client, db_session: AsyncSession, fake_planning: FakePlanning
) -> None:
    masha = await register(client, "masha@example.com")
    petya = await register(client, "petya@example.com")
    olya = await register(client, "olya@example.com")
    opportunity = await FakeCatalog().add(db_session)
    await fake_planning.add_step(db_session, masha, opportunity_id=opportunity.id)
    await fake_planning.add_step(db_session, petya, opportunity_id=opportunity.id)
    await fake_planning.add_step(db_session, olya, "Другая олимпиада")
    event_id = await record(
        db_session, type="deadline_moved", origin=accompaniment.EventOrigin.CRAWLER, opportunity_id=opportunity.id
    )

    await events.process_event(db_session, event_id, NOW)
    await db_session.commit()

    rows = (await db_session.scalars(select(NotificationModel))).all()
    assert sorted((str(row.user_id), row.kind, row.event_id) for row in rows) == sorted(
        [(str(masha), "change", event_id), (str(petya), "change", event_id)]
    )


async def test_event_about_one_person_notifies_only_them(
    client: Client, db_session: AsyncSession, fake_planning: FakePlanning
) -> None:
    masha = await register(client, "masha@example.com")
    await register(client, "petya@example.com")
    event_id = await record(db_session, type="rule_changed", user_id=masha)

    await events.process_event(db_session, event_id, NOW)
    await db_session.commit()

    (row,) = (await db_session.scalars(select(NotificationModel))).all()
    assert (row.user_id, row.kind) == (masha, "change")


async def test_other_event_types_queue_no_notice(client: Client, db_session: AsyncSession) -> None:
    user_id = await register(client)
    event_id = await record(db_session, type="step_result", user_id=user_id)

    await events.process_event(db_session, event_id, NOW)
    await db_session.commit()

    assert (await db_session.scalars(select(NotificationModel))).all() == []


# Staff API


async def make_staff(session: AsyncSession, user_id: uuid.UUID) -> None:
    await session.execute(update(UserModel).where(UserModel.id == user_id).values(is_staff=True))
    await session.commit()


async def test_staff_can_create_an_event_by_hand(client: Client, db_session: AsyncSession) -> None:
    user_id = await register(client)
    await make_staff(db_session, user_id)

    response = await client.post(
        "/api/accompaniment/events",
        json={"type": "rule_changed", "user_id": str(user_id), "payload": {"summary": "ИТМО изменил правила приёма"}},
    )

    assert response.status_code == 201
    body = response.json()
    assert (body["type"], body["origin"], body["user_id"]) == ("rule_changed", "staff", str(user_id))
    assert body["processed_at"] is None
    event = await db_session.get_one(EventModel, uuid.UUID(body["id"]))
    assert event.payload == {"summary": "ИТМО изменил правила приёма"}
    assert len((await db_session.scalars(select(OutboxModel))).all()) == 1


async def test_staff_sees_recent_events_newest_first(client: Client, db_session: AsyncSession) -> None:
    user_id = await register(client)
    await make_staff(db_session, user_id)
    for type_ in ("first", "second"):
        await client.post("/api/accompaniment/events", json={"type": type_})

    response = await client.get("/api/accompaniment/events", params={"limit": 1})

    assert response.status_code == 200
    assert [event["type"] for event in response.json()] == ["second"]


async def test_events_api_is_closed_to_ordinary_users(client: Client, db_session: AsyncSession) -> None:
    await register(client)

    assert (await client.post("/api/accompaniment/events", json={"type": "demo"})).status_code == 403
    assert (await client.get("/api/accompaniment/events")).status_code == 403
    assert (await db_session.scalars(select(EventModel))).all() == []


async def test_staff_event_with_a_bad_type_is_rejected(client: Client, db_session: AsyncSession) -> None:
    user_id = await register(client)
    await make_staff(db_session, user_id)

    response = await client.post("/api/accompaniment/events", json={"type": "плохой тип"})

    assert response.status_code == 422
    assert response.json()["code"] == "invalid_event_type"


async def test_catalog_event_reaches_plans_through_the_programs_it_lists(
    client: Client, db_session: AsyncSession, fake_planning: FakePlanning
) -> None:
    """The catalog lists affected programs in the payload: a changed olympiad touches the programs it serves."""
    user_id = await register(client)
    step = await fake_planning.add_step(db_session, user_id)
    fake_planning.affected_plan_ids = [step.plan_id]
    event_id = await record(
        db_session,
        type="rule_changed",
        origin=accompaniment.EventOrigin.CRAWLER,
        payload={"title": "Олимпиада «Физтех»", "program_ids": [str(uuid.uuid4()), "not-an-id"], "changes": {}},
    )

    await events.process_event(db_session, event_id, NOW)
    await db_session.commit()

    (row,) = (await db_session.scalars(select(NotificationModel))).all()
    assert (row.user_id, row.kind, row.event_id) == (user_id, "change", event_id)
