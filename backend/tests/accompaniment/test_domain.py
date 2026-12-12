"""Rules of accompaniment that need no database: when to remind, quiet hours, the calendar feed, bot texts."""

import uuid
from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from tnavigator.modules.accompaniment.domain import calendar, impact, messages, quiet_hours, schedule
from tnavigator.modules.accompaniment.domain.calendar import CalendarEntry
from tnavigator.modules.accompaniment.domain.events import InvalidEventTypeError, clean_event_type
from tnavigator.modules.accompaniment.domain.quiet_hours import InvalidQuietHoursError, QuietHours
from tnavigator.modules.accompaniment.domain.schedule import Clock, Reminder, StepDeadline
from tnavigator.modules.accompaniment.domain.values import EventType, NotificationKind

MSK = ZoneInfo("Europe/Moscow")
CLOCK = Clock(tz=MSK, send_hour=10)
STEP = uuid.UUID(int=7)
DEADLINE = date(2026, 12, 20)


def msk(day: int, hour: int = 12, minute: int = 0) -> datetime:
    return datetime(2026, 12, day, hour, minute, tzinfo=MSK)


def kinds(now: datetime, *, deadline_reminders: bool = True, is_open: bool = True) -> list[NotificationKind]:
    step = StepDeadline(step_id=STEP, deadline_on=DEADLINE, is_open=is_open)
    due = schedule.due_deadline_reminders([step], now, CLOCK, deadline_reminders=deadline_reminders)
    return [reminder.kind for reminder in due]


# When to remind


def test_nothing_is_due_more_than_a_week_before_the_deadline() -> None:
    assert kinds(msk(13, 9, 59)) == []


def test_week_reminder_is_due_seven_days_before_at_the_send_hour() -> None:
    step = StepDeadline(step_id=STEP, deadline_on=DEADLINE, is_open=True)

    assert schedule.due_deadline_reminders([step], msk(13, 10), CLOCK) == [
        Reminder(NotificationKind.DEADLINE_7D, STEP, datetime(2026, 12, 13, 7, 0, tzinfo=UTC))
    ]
    assert kinds(msk(18, 23)) == [NotificationKind.DEADLINE_7D]


def test_week_reminder_gives_way_to_the_day_reminder() -> None:
    assert kinds(msk(19, 9, 59)) == [NotificationKind.DEADLINE_7D]
    assert kinds(msk(19, 10)) == [NotificationKind.DEADLINE_1D]
    assert kinds(msk(20, 23, 59)) == [NotificationKind.DEADLINE_1D]


def test_after_the_deadline_day_only_the_question_about_the_result_is_due() -> None:
    assert kinds(msk(21, 9)) == []
    assert kinds(msk(21, 10)) == [NotificationKind.RESULT_REQUEST]
    assert kinds(msk(30)) == [NotificationKind.RESULT_REQUEST]


def test_closed_steps_and_steps_without_deadline_get_no_reminders() -> None:
    assert kinds(msk(19, 12), is_open=False) == []
    no_deadline = StepDeadline(step_id=STEP, deadline_on=None, is_open=True)
    assert schedule.due_deadline_reminders([no_deadline], msk(19), CLOCK) == []


def test_with_reminders_off_the_result_is_still_asked() -> None:
    assert kinds(msk(13, 12), deadline_reminders=False) == []
    assert kinds(msk(19, 12), deadline_reminders=False) == []
    assert kinds(msk(21, 12), deadline_reminders=False) == [NotificationKind.RESULT_REQUEST]


def test_reminder_moment_follows_the_deadline() -> None:
    moved = date(2026, 12, 25)

    assert schedule.reminder_moment(NotificationKind.DEADLINE_1D, DEADLINE, CLOCK) == msk(19, 10)
    assert schedule.reminder_moment(NotificationKind.DEADLINE_1D, moved, CLOCK) == msk(24, 10)
    assert schedule.reminder_moment(NotificationKind.WEEKLY_DIGEST, DEADLINE, CLOCK) is None


def test_digest_is_due_on_monday_morning_for_one_day() -> None:
    monday = datetime(2026, 12, 14, 7, 0, tzinfo=UTC)  # 14 December 2026 is a Monday, 10:00 in Moscow

    assert schedule.due_digest(msk(14, 9, 59), CLOCK) is None
    assert schedule.due_digest(msk(14, 10), CLOCK) == Reminder(NotificationKind.WEEKLY_DIGEST, None, monday)
    assert schedule.due_digest(msk(15, 9, 59), CLOCK) == Reminder(NotificationKind.WEEKLY_DIGEST, None, monday)
    assert schedule.due_digest(msk(15, 10), CLOCK) is None
    assert schedule.due_digest(msk(17), CLOCK) is None


def test_deadline_is_missed_only_after_the_grace_days() -> None:
    step = StepDeadline(step_id=STEP, deadline_on=DEADLINE, is_open=True)

    assert schedule.is_missed(step, msk(20, 23), CLOCK, grace_days=1) is False
    assert schedule.is_missed(step, msk(21, 23), CLOCK, grace_days=1) is False
    assert schedule.is_missed(step, msk(22, 0), CLOCK, grace_days=1) is True
    assert schedule.is_missed(step, msk(21, 0), CLOCK, grace_days=0) is True


def test_finished_step_is_never_missed() -> None:
    done = StepDeadline(step_id=STEP, deadline_on=DEADLINE, is_open=False)

    assert schedule.is_missed(done, msk(30), CLOCK, grace_days=1) is False


def test_today_is_taken_in_the_service_time_zone() -> None:
    late_evening_utc = datetime(2026, 12, 20, 22, 30, tzinfo=UTC)

    assert CLOCK.today(late_evening_utc) == date(2026, 12, 21)


# Quiet hours


def test_quiet_hours_may_cross_midnight() -> None:
    night = QuietHours(time(22, 0), time(8, 0))

    assert night.covers(time(23, 30))
    assert night.covers(time(7, 59))
    assert not night.covers(time(8, 0))
    assert not night.covers(time(21, 59))


def test_quiet_hours_within_one_day() -> None:
    lessons = QuietHours(time(9, 0), time(15, 0))

    assert lessons.covers(time(9, 0))
    assert not lessons.covers(time(15, 0))
    assert not lessons.covers(time(8, 59))


@pytest.mark.parametrize(("start", "end"), [("22:00", "22:00"), ("25:00", "08:00"), ("22", "08:00"), (None, "08:00")])
def test_malformed_quiet_hours_are_rejected(start: object, end: object) -> None:
    with pytest.raises(InvalidQuietHoursError):
        quiet_hours.parse(start, end)


def test_quiet_hours_survive_storage() -> None:
    window = quiet_hours.parse("22:30", "07:15")

    assert window.as_json() == {"from": "22:30", "to": "07:15"}
    assert quiet_hours.from_json(window.as_json()) == window
    assert quiet_hours.from_json(None) is None
    assert quiet_hours.from_json({"from": "broken"}) is None


# Calendar feed


def entry(title: str = "Олимпиада", *, done: bool = False, day: date = DEADLINE) -> CalendarEntry:
    return CalendarEntry(step_id=STEP, title=title, deadline_on=day, is_done=done)


def unfolded(feed: str) -> list[str]:
    return feed.replace("\r\n ", "").split("\r\n")


def test_feed_is_a_calendar_with_one_all_day_event_per_step() -> None:
    feed = calendar.build_feed([entry()], datetime(2026, 12, 11, 9, 30, tzinfo=UTC))
    lines = unfolded(feed)

    assert lines[0] == "BEGIN:VCALENDAR"
    assert lines[-2:] == ["END:VCALENDAR", ""]
    assert "VERSION:2.0" in lines
    assert f"UID:step-{STEP}@tnavigator" in lines
    assert "DTSTAMP:20261211T093000Z" in lines
    assert "DTSTART;VALUE=DATE:20261220" in lines
    assert "DTEND;VALUE=DATE:20261221" in lines
    assert "SUMMARY:Дедлайн: Олимпиада" in lines
    assert lines.count("BEGIN:VEVENT") == lines.count("END:VEVENT") == 1


def test_event_uid_stays_the_same_when_the_deadline_moves() -> None:
    now = datetime(2026, 12, 11, tzinfo=UTC)
    before = unfolded(calendar.build_feed([entry()], now))
    after = unfolded(calendar.build_feed([entry(day=date(2026, 12, 27))], now))

    assert [line for line in before if line.startswith("UID:")] == [line for line in after if line.startswith("UID:")]
    assert "DTSTART;VALUE=DATE:20261227" in after


def test_finished_step_is_shown_as_done() -> None:
    lines = unfolded(calendar.build_feed([entry(done=True)], datetime(2026, 12, 11, tzinfo=UTC)))

    assert "SUMMARY:Сделано: Олимпиада" in lines


def test_special_characters_in_titles_are_escaped() -> None:
    lines = unfolded(calendar.build_feed([entry("Курс: Python, Git; основы\nчасть 2")], datetime.now(UTC)))

    assert "SUMMARY:Дедлайн: Курс: Python\\, Git\\; основы\\nчасть 2" in lines


def test_long_lines_are_folded_without_splitting_characters() -> None:
    title = "Заключительный этап всероссийской олимпиады школьников по информатике " * 3
    feed = calendar.build_feed([entry(title.strip())], datetime.now(UTC))

    physical = feed.split("\r\n")
    assert all(len(line.encode()) <= 75 for line in physical)
    assert f"SUMMARY:Дедлайн: {title.strip()}" in unfolded(feed)


def test_empty_feed_is_still_a_valid_calendar() -> None:
    lines = unfolded(calendar.build_feed([], datetime.now(UTC)))

    assert lines[0] == "BEGIN:VCALENDAR"
    assert "BEGIN:VEVENT" not in lines


# Bot texts and buttons


def test_callback_data_round_trips_and_fits_telegram_limit() -> None:
    step_id = uuid.uuid4()
    for action in ("d", "f", "r", "p", "z", "w", "e", "o", "h"):
        data = messages.callback_data(action, step_id)

        assert len(data.encode()) <= 64
        assert messages.parse_callback(data) == (action, step_id)


@pytest.mark.parametrize("data", [None, "", "d", "d:not-a-uuid", f"x:{uuid.UUID(int=1)}", "d:" + "1" * 80])
def test_foreign_callback_data_is_ignored(data: str | None) -> None:
    assert messages.parse_callback(data) is None


def test_result_request_offers_the_three_answers() -> None:
    message = messages.result_request("Олимпиада", DEADLINE, STEP)

    assert message.text == "Дедлайн прошёл 20 декабря: Олимпиада. Как всё прошло?"
    assert [[button.text for button in row] for row in message.keyboard] == [
        ["Сделал", "Не сделал"],
        ["Ввести результат"],
    ]


def test_result_choice_offers_no_numeric_score() -> None:
    message = messages.ask_result("Олимпиада", STEP)

    assert [button.text for row in message.keyboard for button in row] == ["Участник", "Призёр", "Победитель"]


def test_digest_lists_this_week_and_upcoming_deadlines() -> None:
    step = messages.DigestStep("Курс по Python", 6, date(2026, 12, 18))

    message = messages.weekly_digest([step], [step])

    assert message is not None
    assert message.text == (
        "План на неделю\n\nВ работе:\n• Курс по Python, 6 ч\n\nБлижайшие дедлайны:\n• 18 декабря: Курс по Python"
    )


def test_empty_digest_is_not_sent() -> None:
    assert messages.weekly_digest([], []) is None


def test_change_notice_uses_the_summary_when_there_is_one() -> None:
    with_summary = messages.change_notice("deadline_moved", "олимпиада «Высшая проба»: регистрация до 20 октября.")
    without = messages.change_notice("rule_changed", None)

    assert with_summary.text.startswith("Сдвинулся срок: олимпиада «Высшая проба»: регистрация до 20 октября. ")
    assert without.text.startswith("Изменились условия. ")


def test_bot_texts_address_the_person_informally() -> None:
    texts = [messages.LINKED, messages.HELP, messages.START_NOT_LINKED, messages.NOT_LINKED, messages.CHAT_TAKEN]

    for text in texts:
        lowered = text.lower()
        assert " вы " not in f" {lowered} "
        assert "ваш" not in lowered
        assert "!" not in text


# Event types


def test_event_type_is_a_short_identifier() -> None:
    assert clean_event_type(" demo_event ") == "demo_event"
    for bad in ("", "with space", "x" * 33, "событие", "drop;table"):
        with pytest.raises(InvalidEventTypeError):
            clean_event_type(bad)


def test_week_start_is_monday() -> None:
    assert schedule.week_start(date(2026, 12, 20)) == date(2026, 12, 14)
    assert schedule.week_start(date(2026, 12, 14)) == date(2026, 12, 14)
    assert schedule.week_start(date(2026, 12, 14)) + timedelta(days=6) == date(2026, 12, 20)


# What an event did to a plan


def test_change_notice_says_what_the_rebuild_did_to_the_plan() -> None:
    texts = {
        outcome: messages.change_notice("rule_changed", "ИТМО изменил правила приёма", outcome).text
        for outcome in impact.ChangeOutcome
    }

    assert all(text.startswith("Изменились условия: ИТМО изменил правила приёма. ") for text in texts.values())
    assert "принять или отклонить" in texts[impact.ChangeOutcome.PROPOSED]
    assert "всё сделанное сохранено" in texts[impact.ChangeOutcome.PROPOSED]
    assert "план уже обновлён" in texts[impact.ChangeOutcome.AUTO_APPLIED]
    assert texts[impact.ChangeOutcome.NO_CHANGE].endswith("Шаги твоего плана остаются прежними.")
    assert "действует прежняя версия" in texts[impact.ChangeOutcome.FAILED]
    assert len(set(texts.values())) == len(impact.ChangeOutcome)


def test_every_known_event_type_has_its_own_opening_words() -> None:
    heads = {event_type: impact.event_head(event_type.value) for event_type in EventType}

    assert impact.DEFAULT_HEAD not in heads.values()
    assert len(set(heads.values())) == len(EventType)
    assert impact.event_head("interest_added") == impact.DEFAULT_HEAD


def test_reason_of_a_rebuild_names_what_changed_when_the_event_says_it() -> None:
    assert impact.replan_reason("deadline_moved", {"title": "Олимпиада «Высшая проба»."}) == (
        "Сдвинулся срок: Олимпиада «Высшая проба»"
    )
    assert impact.replan_reason("rule_changed", {"summary": "новые правила", "title": "ИТМО"}) == (
        "Изменились условия: новые правила"
    )
    # Without a subject planning's own wording for the event type is used.
    assert impact.replan_reason("step_result", {"status": "failed", "title": "  "}) is None


def test_failed_rebuild_is_noted_in_the_payload_per_plan() -> None:
    first, second = uuid.uuid4(), uuid.uuid4()
    payload = impact.with_failure({"hours_per_week": 4}, first, impact.FailureKind.INVALID, [{"code": "week_overload"}])
    payload = impact.with_failure(payload, second, impact.FailureKind.ERROR)

    assert payload["hours_per_week"] == 4
    assert payload["replan"] == {
        str(first): {"outcome": "invalid", "errors": [{"code": "week_overload"}]},
        str(second): {"outcome": "error", "errors": []},
    }
    assert impact.outcome_of("no_change", first, payload) is impact.ChangeOutcome.FAILED
    assert impact.outcome_of("no_change", uuid.uuid4(), payload) is impact.ChangeOutcome.NO_CHANGE
    assert impact.outcome_of("proposed", uuid.uuid4(), {}) is impact.ChangeOutcome.PROPOSED


def test_proposals_are_the_same_when_they_change_the_same_steps_of_the_same_version() -> None:
    def diff(base: int, week: str) -> dict[str, Any]:
        return {
            "base_version": base,
            "reason": "does not matter",
            "changed": [
                {"step_id": "b", "kind": "removed", "to": None},
                {"step_id": "a", "kind": "moved", "to": {"week_start": week, "hours_planned": 6}},
            ],
            "kept": [],
        }

    reordered = {**diff(1, "2027-01-04"), "changed": list(reversed(diff(1, "2027-01-04")["changed"]))}

    assert impact.proposal_signature(diff(1, "2027-01-04")) == impact.proposal_signature(reordered)
    assert impact.proposal_signature(diff(1, "2027-01-04")) != impact.proposal_signature(diff(2, "2027-01-04"))
    assert impact.proposal_signature(diff(1, "2027-01-04")) != impact.proposal_signature(diff(1, "2027-01-11"))
    assert impact.proposal_signature({"changed": [], "kept": []}) is None
    assert impact.proposal_signature(None) is None
