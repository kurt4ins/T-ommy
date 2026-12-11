"""Reminders end to end: the queue follows the plan, messages go out once, quiet hours and settings are respected."""

import uuid
from collections.abc import Awaitable, Callable
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from tests.accompaniment.conftest import CHAT_ID, LinkTelegram
from tests.accompaniment.fakes import FakeGateway, FakePlanning
from tests.profile.fakes import Client, register
from tnavigator.modules.accompaniment import interface as accompaniment
from tnavigator.modules.accompaniment.application import events, reminders
from tnavigator.modules.accompaniment.application.reminders import Delivery
from tnavigator.modules.accompaniment.application.telegram import TelegramDeliveryError
from tnavigator.modules.accompaniment.infrastructure import repository, tasks
from tnavigator.modules.accompaniment.infrastructure.models import EventModel, NotificationModel
from tnavigator.modules.planning import interface as planning

MSK = ZoneInfo("Europe/Moscow")
DEADLINE = date(2026, 12, 20)

type TurnOff = Callable[[], Awaitable[None]]


def msk(day: int, hour: int = 12, minute: int = 0) -> datetime:
    return datetime(2026, 12, day, hour, minute, tzinfo=MSK)


async def rows(session: AsyncSession) -> list[NotificationModel]:
    await session.rollback()
    found = await session.scalars(
        select(NotificationModel).order_by(NotificationModel.scheduled_at).execution_options(populate_existing=True)
    )
    return list(found)


async def tick(session: AsyncSession, user_id: uuid.UUID, gateway: FakeGateway, now: datetime) -> list[Delivery]:
    """One pass of the periodic work for one person: bring the queue up to date, then send what is due."""
    await reminders.plan_user_reminders(session, user_id, now)
    await session.commit()
    outcomes = []
    for notification_id in await repository.list_due_notification_ids(session, now, limit=100):
        outcomes.append(await reminders.deliver(session, notification_id, gateway, now))
        await session.commit()
    return outcomes


async def test_reminders_go_out_a_week_and_a_day_before_and_the_question_after(
    client: Client, db_session: AsyncSession, fake_planning: FakePlanning, link_telegram: LinkTelegram
) -> None:
    user_id = await register(client)
    await link_telegram()
    step = await fake_planning.add_step(db_session, user_id, "Олимпиада «Высшая проба»", deadline_on=DEADLINE)
    gateway = FakeGateway()

    await tick(db_session, user_id, gateway, msk(12))
    assert gateway.sent == []

    await tick(db_session, user_id, gateway, msk(13, 10, 5))
    await tick(db_session, user_id, gateway, msk(19, 10, 5))
    await tick(db_session, user_id, gateway, msk(21, 10, 5))

    assert gateway.texts == [
        "Через 7 дней дедлайн: Олимпиада «Высшая проба». Срок 20 декабря.",
        "Завтра дедлайн: Олимпиада «Высшая проба». Срок 20 декабря.",
        "Дедлайн прошёл 20 декабря: Олимпиада «Высшая проба». Как всё прошло?",
    ]
    assert {chat_id for chat_id, _ in gateway.sent} == {CHAT_ID}
    question = gateway.sent[-1][1]
    assert [button.data for row in question.keyboard for button in row] == [
        f"d:{step.id}",
        f"f:{step.id}",
        f"r:{step.id}",
    ]


async def test_repeated_passes_never_send_a_reminder_twice(
    client: Client, db_session: AsyncSession, fake_planning: FakePlanning, link_telegram: LinkTelegram
) -> None:
    user_id = await register(client)
    await link_telegram()
    await fake_planning.add_step(db_session, user_id, deadline_on=DEADLINE)
    gateway = FakeGateway()

    for minute in (0, 10, 20, 30):
        await tick(db_session, user_id, gateway, msk(13, 11, minute))

    assert len(gateway.sent) == 1
    (row,) = await rows(db_session)
    assert (row.kind, row.status, row.sent_at) == ("deadline_7d", "sent", msk(13, 11, 0))


async def test_a_sent_message_is_not_delivered_again(
    client: Client, db_session: AsyncSession, fake_planning: FakePlanning, link_telegram: LinkTelegram
) -> None:
    user_id = await register(client)
    await link_telegram()
    await fake_planning.add_step(db_session, user_id, deadline_on=DEADLINE)
    gateway = FakeGateway()
    await tick(db_session, user_id, gateway, msk(13, 11))
    (row,) = await rows(db_session)

    assert await reminders.deliver(db_session, row.id, gateway, msk(13, 12)) is Delivery.SKIPPED
    assert len(gateway.sent) == 1


async def test_nothing_is_queued_for_a_person_without_telegram(
    client: Client, db_session: AsyncSession, fake_planning: FakePlanning
) -> None:
    user_id = await register(client)
    await fake_planning.add_step(db_session, user_id, deadline_on=DEADLINE)
    gateway = FakeGateway()

    await tick(db_session, user_id, gateway, msk(13, 11))

    assert await rows(db_session) == []
    assert gateway.sent == []


async def test_unlinking_telegram_cancels_what_was_waiting(
    client: Client, db_session: AsyncSession, fake_planning: FakePlanning, link_telegram: LinkTelegram
) -> None:
    user_id = await register(client)
    await link_telegram()
    await fake_planning.add_step(db_session, user_id, deadline_on=DEADLINE)
    gateway = FakeGateway()
    await tick(db_session, user_id, gateway, msk(13, 23))  # quiet hours: queued, not sent
    await client.delete("/api/accounts/telegram")

    await tick(db_session, user_id, gateway, msk(14, 11))

    assert [row.status for row in await rows(db_session)] == ["cancelled"]
    assert gateway.sent == []


async def test_reminder_waits_for_the_end_of_quiet_hours(
    client: Client, db_session: AsyncSession, fake_planning: FakePlanning, link_telegram: LinkTelegram
) -> None:
    user_id = await register(client)
    await link_telegram()
    await client.put(
        "/api/accompaniment/notification-settings",
        json={"deadline_reminders": True, "weekly_digest": True, "quiet_hours": {"from": "09:00", "to": "15:00"}},
    )
    await fake_planning.add_step(db_session, user_id, deadline_on=DEADLINE)
    gateway = FakeGateway()

    assert await tick(db_session, user_id, gateway, msk(13, 10, 5)) == [Delivery.WAITING]
    assert await tick(db_session, user_id, gateway, msk(13, 14, 55)) == [Delivery.WAITING]
    assert gateway.sent == []

    assert await tick(db_session, user_id, gateway, msk(13, 15, 0)) == [Delivery.SENT]
    assert len(gateway.sent) == 1


async def test_default_quiet_hours_hold_messages_at_night(
    client: Client, db_session: AsyncSession, fake_planning: FakePlanning, link_telegram: LinkTelegram
) -> None:
    user_id = await register(client)
    await link_telegram()
    await fake_planning.add_step(db_session, user_id, deadline_on=DEADLINE)
    gateway = FakeGateway()

    assert await tick(db_session, user_id, gateway, msk(13, 22, 30)) == [Delivery.WAITING]
    assert await tick(db_session, user_id, gateway, msk(14, 8, 0)) == [Delivery.SENT]


async def test_week_reminder_that_waited_too_long_is_dropped_for_the_day_reminder(
    client: Client, db_session: AsyncSession, fake_planning: FakePlanning, link_telegram: LinkTelegram
) -> None:
    user_id = await register(client)
    await link_telegram()
    await fake_planning.add_step(db_session, user_id, deadline_on=DEADLINE)
    gateway = FakeGateway()
    await tick(db_session, user_id, gateway, msk(13, 23))  # queued in quiet hours

    await tick(db_session, user_id, gateway, msk(19, 10, 5))

    assert gateway.texts == ["Завтра дедлайн: Олимпиада «Высшая проба». Срок 20 декабря."]
    assert [(row.kind, row.status) for row in await rows(db_session)] == [
        ("deadline_7d", "cancelled"),
        ("deadline_1d", "sent"),
    ]


async def test_finished_step_is_not_reminded_about(
    client: Client, db_session: AsyncSession, fake_planning: FakePlanning, link_telegram: LinkTelegram
) -> None:
    user_id = await register(client)
    await link_telegram()
    step = await fake_planning.add_step(db_session, user_id, deadline_on=DEADLINE)
    gateway = FakeGateway()
    await tick(db_session, user_id, gateway, msk(13, 23))
    fake_planning.change(step.id, status=planning.StepStatus.DONE)

    await tick(db_session, user_id, gateway, msk(14, 11))
    await tick(db_session, user_id, gateway, msk(21, 11))

    assert gateway.sent == []
    assert [row.status for row in await rows(db_session)] == ["cancelled"]


async def test_step_finished_between_queueing_and_sending_is_not_reminded_about(
    client: Client, db_session: AsyncSession, fake_planning: FakePlanning, link_telegram: LinkTelegram
) -> None:
    user_id = await register(client)
    await link_telegram()
    step = await fake_planning.add_step(db_session, user_id, deadline_on=DEADLINE)
    gateway = FakeGateway()
    await reminders.plan_user_reminders(db_session, user_id, msk(13, 11))
    await db_session.commit()
    (row,) = await rows(db_session)
    fake_planning.change(step.id, status=planning.StepStatus.DONE)

    assert await reminders.deliver(db_session, row.id, gateway, msk(13, 11)) is Delivery.CANCELLED
    assert gateway.sent == []


async def test_moved_deadline_moves_the_reminders(
    client: Client, db_session: AsyncSession, fake_planning: FakePlanning, link_telegram: LinkTelegram
) -> None:
    user_id = await register(client)
    await link_telegram()
    step = await fake_planning.add_step(db_session, user_id, deadline_on=DEADLINE)
    gateway = FakeGateway()
    await tick(db_session, user_id, gateway, msk(13, 23))  # the week reminder is queued for the old date
    fake_planning.change(step.id, deadline_on=date(2026, 12, 27))

    await tick(db_session, user_id, gateway, msk(15, 11))
    assert gateway.sent == []
    await tick(db_session, user_id, gateway, msk(20, 11))

    assert gateway.texts == ["Через 7 дней дедлайн: Олимпиада «Высшая проба». Срок 27 декабря."]
    assert [(row.status, row.scheduled_at) for row in await rows(db_session)] == [
        ("cancelled", msk(13, 10)),
        ("sent", msk(20, 10)),
    ]


async def test_reminders_can_be_turned_off_but_the_result_is_still_asked(
    client: Client, db_session: AsyncSession, fake_planning: FakePlanning, link_telegram: LinkTelegram
) -> None:
    user_id = await register(client)
    await link_telegram()
    await client.put(
        "/api/accompaniment/notification-settings",
        json={"deadline_reminders": False, "weekly_digest": False, "quiet_hours": None},
    )
    await fake_planning.add_step(db_session, user_id, deadline_on=DEADLINE)
    gateway = FakeGateway()

    for now in (msk(13, 11), msk(14, 11), msk(19, 11), msk(21, 11)):
        await tick(db_session, user_id, gateway, now)

    assert gateway.texts == ["Дедлайн прошёл 20 декабря: Олимпиада «Высшая проба». Как всё прошло?"]


async def test_person_who_blocked_the_bot_is_not_retried(
    client: Client, db_session: AsyncSession, fake_planning: FakePlanning, link_telegram: LinkTelegram
) -> None:
    user_id = await register(client)
    await link_telegram()
    await fake_planning.add_step(db_session, user_id, deadline_on=DEADLINE)
    gateway = FakeGateway()
    gateway.fail_with = TelegramDeliveryError("blocked", permanent=True)

    assert await tick(db_session, user_id, gateway, msk(13, 11)) == [Delivery.FAILED]
    gateway.fail_with = None
    assert await tick(db_session, user_id, gateway, msk(13, 12)) == []

    assert [row.status for row in await rows(db_session)] == ["failed"]


async def test_temporary_telegram_failure_is_retried(
    client: Client, db_session: AsyncSession, fake_planning: FakePlanning, link_telegram: LinkTelegram
) -> None:
    user_id = await register(client)
    await link_telegram()
    await fake_planning.add_step(db_session, user_id, deadline_on=DEADLINE)
    gateway = FakeGateway()
    gateway.fail_with = TelegramDeliveryError("timeout", permanent=False)

    assert await tick(db_session, user_id, gateway, msk(13, 11)) == [Delivery.WAITING]
    gateway.fail_with = None
    assert await tick(db_session, user_id, gateway, msk(13, 12)) == [Delivery.SENT]

    assert len(gateway.sent) == 1


# Weekly digest


async def test_digest_on_monday_lists_the_week_and_the_nearest_deadlines(
    client: Client, db_session: AsyncSession, fake_planning: FakePlanning, link_telegram: LinkTelegram
) -> None:
    user_id = await register(client)
    await link_telegram()
    await fake_planning.add_step(
        db_session,
        user_id,
        "Курс по Python",
        week_start=date(2026, 12, 7),
        week_end=date(2026, 12, 20),
        hours_planned=6,
    )
    await fake_planning.add_step(db_session, user_id, "Регистрация на олимпиаду", deadline_on=date(2026, 12, 18))
    await fake_planning.add_step(db_session, user_id, "Экзамен", deadline_on=date(2027, 2, 1))
    await fake_planning.add_step(
        db_session, user_id, "Уже сделано", deadline_on=date(2026, 12, 16), status=planning.StepStatus.DONE
    )
    gateway = FakeGateway()

    await tick(db_session, user_id, gateway, msk(14, 10, 5))  # Monday
    await tick(db_session, user_id, gateway, msk(14, 10, 15))

    digests = [text for text in gateway.texts if text.startswith("План на неделю")]
    assert digests == [
        "План на неделю\n\nВ работе:\n• Курс по Python, 6 ч\n• Регистрация на олимпиаду, 6 ч\n\n"
        "Ближайшие дедлайны:\n• 18 декабря: Регистрация на олимпиаду"
    ]


async def test_digest_is_not_sent_midweek_or_when_turned_off(
    client: Client, db_session: AsyncSession, fake_planning: FakePlanning, link_telegram: LinkTelegram
) -> None:
    user_id = await register(client)
    await link_telegram()
    await fake_planning.add_step(db_session, user_id, "Курс", week_start=date(2026, 12, 7), week_end=date(2026, 12, 27))
    gateway = FakeGateway()

    await tick(db_session, user_id, gateway, msk(16, 11))
    await client.put(
        "/api/accompaniment/notification-settings",
        json={"deadline_reminders": True, "weekly_digest": False, "quiet_hours": None},
    )
    await tick(db_session, user_id, gateway, msk(21, 11))

    assert gateway.sent == []


async def test_person_without_open_steps_gets_no_digest(
    client: Client, db_session: AsyncSession, fake_planning: FakePlanning, link_telegram: LinkTelegram
) -> None:
    user_id = await register(client)
    await link_telegram()
    await fake_planning.add_step(db_session, user_id, "Курс", status=planning.StepStatus.DONE)
    gateway = FakeGateway()

    await tick(db_session, user_id, gateway, msk(14, 11))

    assert await rows(db_session) == []


# Change notices


async def test_change_notice_is_delivered_with_the_summary(
    client: Client, db_session: AsyncSession, fake_planning: FakePlanning, link_telegram: LinkTelegram
) -> None:
    user_id = await register(client)
    await link_telegram()
    now = datetime.now(UTC).replace(hour=9)  # noon in Moscow, outside quiet hours
    event_id = await accompaniment.record_event(
        db_session,
        type=accompaniment.EventType.RULE_CHANGED,
        origin=accompaniment.EventOrigin.STAFF,
        user_id=user_id,
        payload={"summary": "ИТМО изменил правила приёма"},
    )
    await events.process_event(db_session, event_id, now)
    await db_session.commit()
    gateway = FakeGateway()
    (row,) = await rows(db_session)

    assert await reminders.deliver(db_session, row.id, gateway, now) is Delivery.SENT
    await db_session.commit()

    assert gateway.texts == [
        "Изменились условия: ИТМО изменил правила приёма. Открой план на сайте, чтобы посмотреть, что это меняет."
    ]
    # Scheduled reminders are reconciled with the plan; a change notice is not theirs to cancel.
    await reminders.plan_user_reminders(db_session, user_id, now)
    assert [r.status for r in await rows(db_session)] == ["sent"]


async def test_change_notice_goes_out_as_soon_as_the_event_is_processed(  # noqa: PLR0917
    client: Client,
    db_session: AsyncSession,
    fake_planning: FakePlanning,
    link_telegram: LinkTelegram,
    no_quiet_hours: TurnOff,
    gateway: FakeGateway,
) -> None:
    user_id = await register(client)
    await link_telegram()
    await no_quiet_hours()
    event_id = await accompaniment.record_event(
        db_session,
        type=accompaniment.EventType.DEADLINE_MOVED,
        origin=accompaniment.EventOrigin.CRAWLER,
        user_id=user_id,
        payload={"summary": "олимпиада «Физтех»: регистрация до 20 января"},
    )
    await db_session.commit()

    result = await (await tasks.process_event.kiq(str(event_id))).wait_result(timeout=5)

    assert result.return_value is True
    assert gateway.texts == [
        "Сдвинулся срок: олимпиада «Физтех»: регистрация до 20 января. "
        "Открой план на сайте, чтобы посмотреть, что это меняет."
    ]


# Missed deadlines


async def test_unmarked_step_is_reported_as_missed_once_after_the_grace_day(
    client: Client, db_session: AsyncSession, fake_planning: FakePlanning
) -> None:
    user_id = await register(client)
    step = await fake_planning.add_step(db_session, user_id, deadline_on=DEADLINE)

    assert await reminders.report_missed_deadlines(db_session, user_id, msk(21, 23)) == 0
    assert await reminders.report_missed_deadlines(db_session, user_id, msk(22, 1)) == 1
    await db_session.commit()
    assert await reminders.report_missed_deadlines(db_session, user_id, msk(23, 1)) == 0
    await db_session.commit()

    (event,) = (await db_session.scalars(select(EventModel))).all()
    assert (event.type, event.origin, event.user_id, event.step_id) == ("deadline_missed", "system", user_id, step.id)
    assert event.payload == {"deadline_on": "2026-12-20", "title": step.title}


async def test_answered_step_is_not_reported_as_missed(
    client: Client, db_session: AsyncSession, fake_planning: FakePlanning
) -> None:
    user_id = await register(client)
    await fake_planning.add_step(db_session, user_id, deadline_on=DEADLINE, status=planning.StepStatus.FAILED)
    await fake_planning.add_step(db_session, user_id, deadline_on=DEADLINE, status=planning.StepStatus.DONE)

    assert await reminders.report_missed_deadlines(db_session, user_id, msk(25)) == 0


async def test_moved_deadline_can_be_missed_again(
    client: Client, db_session: AsyncSession, fake_planning: FakePlanning
) -> None:
    user_id = await register(client)
    step = await fake_planning.add_step(db_session, user_id, deadline_on=DEADLINE)
    await reminders.report_missed_deadlines(db_session, user_id, msk(22, 1))
    await db_session.commit()
    fake_planning.change(step.id, deadline_on=date(2026, 12, 24))

    assert await reminders.report_missed_deadlines(db_session, user_id, msk(25, 1)) == 0
    assert await reminders.report_missed_deadlines(db_session, user_id, msk(26, 1)) == 1


# Periodic tasks


async def test_periodic_tasks_walk_everyone_who_finished_onboarding(  # noqa: PLR0917
    client: Client,
    db_session: AsyncSession,
    fake_planning: FakePlanning,
    link_telegram: LinkTelegram,
    no_quiet_hours: TurnOff,
    gateway: FakeGateway,
) -> None:
    user_id = await register(client)
    await client.put(
        "/api/profile",
        json={
            "track": "school", "grade": 10, "region": "Москва", "hours_per_week": 8,
            "paid_prep": False, "paid_tuition": False,
        },
    )  # fmt: skip
    await link_telegram()
    await no_quiet_hours()
    today = datetime.now(MSK).date()
    overdue = await fake_planning.add_step(
        db_session, user_id, "Просроченный шаг", deadline_on=today - timedelta(days=5)
    )

    sent = await (await tasks.schedule_reminders.kiq()).wait_result(timeout=10)
    missed = await (await tasks.report_missed_deadlines.kiq()).wait_result(timeout=10)
    again = await (await tasks.deliver_notifications.kiq()).wait_result(timeout=10)

    assert (sent.return_value, missed.return_value, again.return_value) == (1, 1, 0)
    assert len(gateway.sent) == 1
    assert gateway.texts[0].endswith("Просроченный шаг. Как всё прошло?")
    await db_session.rollback()
    (event,) = (await db_session.scalars(select(EventModel))).all()
    assert (event.type, event.step_id) == ("deadline_missed", overdue.id)


async def test_one_persons_failure_does_not_stop_the_others(  # noqa: PLR0917
    monkeypatch: pytest.MonkeyPatch,
    client: Client,
    db_session: AsyncSession,
    fake_planning: FakePlanning,
    link_telegram: LinkTelegram,
    no_quiet_hours: TurnOff,
    gateway: FakeGateway,
) -> None:
    answers = {
        "track": "school", "grade": 10, "region": "Москва", "hours_per_week": 8,
        "paid_prep": False, "paid_tuition": False,
    }  # fmt: skip
    broken = await register(client, "broken@example.com")
    await client.put("/api/profile", json=answers)
    fine = await register(client, "fine@example.com")
    await client.put("/api/profile", json=answers)
    await link_telegram()
    await no_quiet_hours()
    today = datetime.now(MSK).date()
    await fake_planning.add_step(db_session, fine, deadline_on=today - timedelta(days=5))
    real = fake_planning.get_accepted_version

    async def failing(session: AsyncSession, user_id: uuid.UUID) -> planning.PlanVersion | None:
        if user_id == broken:
            raise RuntimeError("plan is unreadable")
        return await real(session, user_id)

    monkeypatch.setattr(planning, "get_accepted_version", failing)

    missed = await (await tasks.report_missed_deadlines.kiq()).wait_result(timeout=10)

    assert missed.return_value == 1


async def test_without_a_bot_token_nothing_is_sent(
    client: Client, db_session: AsyncSession, fake_planning: FakePlanning, link_telegram: LinkTelegram
) -> None:
    user_id = await register(client)
    await link_telegram()
    await fake_planning.add_step(db_session, user_id, deadline_on=datetime.now(MSK).date() - timedelta(days=5))
    await reminders.plan_user_reminders(db_session, user_id, datetime.now(UTC))
    await db_session.commit()

    result = await (await tasks.deliver_notifications.kiq()).wait_result(timeout=10)

    assert result.return_value == 0
    assert [row.status for row in await rows(db_session)] == ["pending"]


async def test_change_notice_names_the_opportunity_when_the_catalog_gives_only_a_title(
    client: Client, db_session: AsyncSession, fake_planning: FakePlanning, link_telegram: LinkTelegram
) -> None:
    user_id = await register(client)
    await link_telegram()
    now = datetime.now(UTC).replace(hour=9)
    event_id = await accompaniment.record_event(
        db_session,
        type=accompaniment.EventType.DEADLINE_MOVED,
        origin=accompaniment.EventOrigin.CRAWLER,
        user_id=user_id,
        payload={"title": "Олимпиада «Высшая проба»", "url": "https://example.com", "version": 2, "changes": {}},
    )
    await events.process_event(db_session, event_id, now)
    await db_session.commit()
    gateway = FakeGateway()
    (row,) = await rows(db_session)

    await reminders.deliver(db_session, row.id, gateway, now)

    assert gateway.texts == [
        "Сдвинулся срок: Олимпиада «Высшая проба». Открой план на сайте, чтобы посмотреть, что это меняет."
    ]
