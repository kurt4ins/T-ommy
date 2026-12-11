"""The calendar subscription link and the notification settings over HTTP."""

from datetime import date
from urllib.parse import urlsplit

from sqlalchemy.ext.asyncio import AsyncSession

from tests.accompaniment.fakes import FakePlanning
from tests.profile.fakes import Client, register
from tnavigator.modules.planning import interface as planning

SETTINGS = "/api/accompaniment/notification-settings"


async def feed_path(client: Client) -> str:
    response = await client.get("/api/accompaniment/calendar")
    assert response.status_code == 200
    return str(urlsplit(response.json()["url"]).path)


def unfolded(feed: str) -> list[str]:
    return feed.replace("\r\n ", "").split("\r\n")


# Calendar


async def test_calendar_link_is_personal_and_secret(client: Client) -> None:
    await register(client, "masha@example.com")
    masha = await feed_path(client)
    await register(client, "petya@example.com")
    petya = await feed_path(client)

    assert masha != petya
    assert masha.startswith("/api/accompaniment/calendar/")
    assert masha.endswith("/plan.ics")
    assert len(masha.split("/")[4]) >= 32


async def test_calendar_reads_the_feed_without_signing_in(
    client: Client, db_session: AsyncSession, fake_planning: FakePlanning
) -> None:
    user_id = await register(client)
    step = await fake_planning.add_step(db_session, user_id, "Регистрация на олимпиаду", deadline_on=date(2026, 12, 20))
    await fake_planning.add_step(db_session, user_id, "Курс без срока")
    await fake_planning.add_step(
        db_session, user_id, "Сданный пробник", deadline_on=date(2026, 12, 5), status=planning.StepStatus.DONE
    )
    await fake_planning.add_step(
        db_session, user_id, "Больше не нужен", deadline_on=date(2026, 12, 25), status=planning.StepStatus.NOT_NEEDED
    )
    path = await feed_path(client)
    client.cookies.clear()

    response = await client.get(path)

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/calendar")
    assert "private" in response.headers["cache-control"]
    lines = unfolded(response.text)
    assert [line for line in lines if line.startswith("SUMMARY:")] == [
        "SUMMARY:Сделано: Сданный пробник",
        "SUMMARY:Дедлайн: Регистрация на олимпиаду",
    ]
    assert f"UID:step-{step.id}@tnavigator" in lines
    assert "DTSTART;VALUE=DATE:20261220" in lines


async def test_moved_deadline_updates_the_same_calendar_event(
    client: Client, db_session: AsyncSession, fake_planning: FakePlanning
) -> None:
    user_id = await register(client)
    step = await fake_planning.add_step(db_session, user_id, deadline_on=date(2026, 12, 20))
    path = await feed_path(client)
    before = unfolded((await client.get(path)).text)
    fake_planning.change(step.id, deadline_on=date(2026, 12, 27))

    after = unfolded((await client.get(path)).text)

    uid = f"UID:step-{step.id}@tnavigator"
    assert before.count(uid) == after.count(uid) == 1
    assert "DTSTART;VALUE=DATE:20261220" in before
    assert "DTSTART;VALUE=DATE:20261227" in after
    assert "DTSTART;VALUE=DATE:20261220" not in after


async def test_person_without_a_plan_gets_an_empty_calendar(client: Client, fake_planning: FakePlanning) -> None:
    await register(client)

    response = await client.get(await feed_path(client))

    assert response.status_code == 200
    assert "BEGIN:VCALENDAR" in response.text
    assert "BEGIN:VEVENT" not in response.text


async def test_unknown_calendar_token_is_not_found(client: Client) -> None:
    response = await client.get("/api/accompaniment/calendar/not-a-real-token/plan.ics")

    assert response.status_code == 404
    assert response.json()["code"] == "calendar_not_found"


async def test_rotation_issues_a_new_link_and_kills_the_old_one(client: Client, fake_planning: FakePlanning) -> None:
    await register(client)
    old = await feed_path(client)

    response = await client.post("/api/accompaniment/calendar/rotate")

    assert response.status_code == 200
    new = urlsplit(response.json()["url"]).path
    assert new != old
    assert await feed_path(client) == new
    assert (await client.get(old)).status_code == 404
    assert (await client.get(new)).status_code == 200


async def test_calendar_link_requires_sign_in(client: Client) -> None:
    assert (await client.get("/api/accompaniment/calendar")).status_code == 401
    assert (await client.post("/api/accompaniment/calendar/rotate")).status_code == 401


# Notification settings


async def test_defaults_are_everything_on_and_silence_at_night(client: Client) -> None:
    await register(client)

    response = await client.get(SETTINGS)

    assert response.status_code == 200
    assert response.json() == {
        "deadline_reminders": True,
        "weekly_digest": True,
        "quiet_hours": {"from": "22:00", "to": "08:00"},
    }


async def test_settings_are_saved_per_person(client: Client) -> None:
    await register(client, "masha@example.com")
    saved = {"deadline_reminders": False, "weekly_digest": True, "quiet_hours": {"from": "21:30", "to": "09:00"}}

    response = await client.put(SETTINGS, json=saved)

    assert response.status_code == 200
    assert response.json() == saved
    assert (await client.get(SETTINGS)).json() == saved
    await register(client, "petya@example.com")
    assert (await client.get(SETTINGS)).json()["deadline_reminders"] is True


async def test_quiet_hours_can_be_turned_off(client: Client) -> None:
    await register(client)

    await client.put(SETTINGS, json={"deadline_reminders": True, "weekly_digest": True, "quiet_hours": None})

    assert (await client.get(SETTINGS)).json()["quiet_hours"] is None


async def test_malformed_quiet_hours_are_rejected(client: Client) -> None:
    await register(client)

    response = await client.put(
        SETTINGS,
        json={"deadline_reminders": True, "weekly_digest": True, "quiet_hours": {"from": "25:00", "to": "08:00"}},
    )

    assert response.status_code == 422
    assert response.json()["code"] == "invalid_quiet_hours"
    assert (await client.get(SETTINGS)).json()["quiet_hours"] == {"from": "22:00", "to": "08:00"}


async def test_settings_require_sign_in(client: Client) -> None:
    assert (await client.get(SETTINGS)).status_code == 401


async def test_bot_address_is_reported_when_configured(client: Client) -> None:
    await register(client)

    response = await client.get("/api/accompaniment/telegram")

    assert response.status_code == 200
    assert response.json() == {"configured": False, "username": None, "link_template": None}
