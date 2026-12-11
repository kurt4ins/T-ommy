"""HTTP endpoints of the accompaniment module."""

import uuid
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Annotated, Any

import msgspec
from litestar import Controller, Response, get, post, put
from litestar.params import Body, FromPath, QueryParameter
from litestar.status_codes import HTTP_200_OK, HTTP_201_CREATED

from tnavigator.config import get_settings
from tnavigator.errors import NotFoundError
from tnavigator.modules.accompaniment.application import calendar, events, replanning, settings
from tnavigator.modules.accompaniment.application.settings import NotificationSettings
from tnavigator.modules.accompaniment.domain import quiet_hours
from tnavigator.modules.accompaniment.domain.events import Event
from tnavigator.modules.accompaniment.domain.impact import ChangeOutcome, Impact
from tnavigator.modules.accompaniment.domain.values import EventOrigin, ImpactResolution
from tnavigator.modules.accounts.interface import AuthRequest, require_staff
from tnavigator.web import DbSession

MAX_EVENTS_PAGE = 200


class CalendarNotFoundError(NotFoundError):
    code = "calendar_not_found"
    detail = "Календарь не найден. Возможно, ссылку заменили"


class EventNotFoundError(NotFoundError):
    code = "event_not_found"
    detail = "Такого события нет"


class QuietHoursBody(msgspec.Struct):
    """Local time of the service (Moscow by default), ``HH:MM``. The window may cross midnight."""

    start: str = msgspec.field(name="from")
    end: str = msgspec.field(name="to")


class NotificationSettingsBody(msgspec.Struct):
    deadline_reminders: bool
    """Reminders 7 days and 1 day before a deadline."""
    weekly_digest: bool
    quiet_hours: QuietHoursBody | None
    """``null`` turns quiet hours off."""


class CalendarResponse(msgspec.Struct):
    url: str
    """Secret subscription link. Whoever has it can read the deadlines."""


class TelegramBotResponse(msgspec.Struct):
    configured: bool
    username: str | None
    link_template: str | None
    """Put the one-time code in place of ``{code}`` to get a link that opens the bot and links the account."""


class EventRequest(msgspec.Struct):
    type: str
    user_id: uuid.UUID | None = None
    opportunity_id: uuid.UUID | None = None
    program_id: uuid.UUID | None = None
    step_id: uuid.UUID | None = None
    payload: dict[str, Any] = {}


class ImpactResponse(msgspec.Struct):
    plan_id: uuid.UUID
    resolution: ImpactResolution
    outcome: ChangeOutcome
    """The resolution, or ``failed`` when the plan stays because the rebuild did not pass the check."""
    plan_version_id: uuid.UUID | None
    """The version the event led to: accepted at once for ``auto_applied``, waiting for the person for ``proposed``."""


class PlanChangeResponse(msgspec.Struct):
    event_id: uuid.UUID
    type: str
    origin: EventOrigin
    happened_at: datetime
    summary: str
    """One line in Russian: what happened."""
    outcome: ChangeOutcome
    plan_version_id: uuid.UUID | None
    version_number: int | None
    version_status: str | None
    """``proposed`` means the new version still waits for a decision."""
    version_summary: str | None
    """What the rebuild changed, in words: from planning's diff, or the agent's when it has explained the version."""
    source_url: str | None


class EventResponse(msgspec.Struct):
    id: uuid.UUID
    type: str
    origin: EventOrigin
    user_id: uuid.UUID | None
    opportunity_id: uuid.UUID | None
    program_id: uuid.UUID | None
    step_id: uuid.UUID | None
    payload: dict[str, Any]
    created_at: datetime
    processed_at: datetime | None
    impacts: list[ImpactResponse] = []
    """Plans the event touched and how it ended for each. Empty until the event is processed."""


def _settings_body(value: NotificationSettings) -> NotificationSettingsBody:
    window = value.quiet_hours
    return NotificationSettingsBody(
        deadline_reminders=value.deadline_reminders,
        weekly_digest=value.weekly_digest,
        quiet_hours=QuietHoursBody(start=f"{window.start:%H:%M}", end=f"{window.end:%H:%M}") if window else None,
    )


def _event_response(event: Event, impacts: Sequence[Impact] = ()) -> EventResponse:
    return EventResponse(
        id=event.id,
        type=event.type,
        origin=EventOrigin(event.origin),
        user_id=event.user_id,
        opportunity_id=event.opportunity_id,
        program_id=event.program_id,
        step_id=event.step_id,
        payload=event.payload,
        created_at=event.created_at,
        processed_at=event.processed_at,
        impacts=[ImpactResponse(i.plan_id, i.resolution, i.outcome, i.plan_version_id) for i in impacts],
    )


class AccompanimentController(Controller):
    path = "/api/accompaniment"
    tags = ("accompaniment",)

    @get("/notification-settings", summary="What the bot sends and when it stays silent")
    async def read_settings(self, request: AuthRequest, db_session: DbSession) -> NotificationSettingsBody:
        return _settings_body(await settings.get_settings(db_session, request.user.id))

    @put("/notification-settings", summary="Change notification settings")
    async def save_settings(
        self, request: AuthRequest, data: Annotated[NotificationSettingsBody, Body()], db_session: DbSession
    ) -> NotificationSettingsBody:
        window = quiet_hours.parse(data.quiet_hours.start, data.quiet_hours.end) if data.quiet_hours else None
        saved = await settings.save_settings(
            db_session,
            request.user.id,
            NotificationSettings(
                deadline_reminders=data.deadline_reminders, weekly_digest=data.weekly_digest, quiet_hours=window
            ),
        )
        return _settings_body(saved)

    @get("/telegram", summary="How to reach the bot")
    async def telegram_bot(self) -> TelegramBotResponse:
        app_settings = get_settings()
        username = app_settings.telegram_bot_username
        return TelegramBotResponse(
            configured=app_settings.telegram_bot_token is not None,
            username=username,
            link_template=f"https://t.me/{username}?start={{code}}" if username else None,
        )

    @get("/calendar", summary="The personal calendar subscription link")
    async def calendar_link(self, request: AuthRequest, db_session: DbSession) -> CalendarResponse:
        return CalendarResponse(url=await calendar.get_subscription_url(db_session, request.user.id))

    @post("/calendar/rotate", status_code=HTTP_200_OK, summary="Replace the calendar link; the old one stops working")
    async def rotate_calendar_link(self, request: AuthRequest, db_session: DbSession) -> CalendarResponse:
        return CalendarResponse(url=await calendar.rotate_subscription_url(db_session, request.user.id))

    @get(
        "/calendar/{token:str}/plan.ics",
        exclude_from_auth=True,
        media_type="text/calendar",
        summary="The calendar feed. The token in the address is the only protection",
    )
    async def calendar_feed(self, token: FromPath[str], db_session: DbSession) -> Response[str]:
        feed = await calendar.feed_for_token(db_session, token, datetime.now(UTC))
        if feed is None:
            raise CalendarNotFoundError
        return Response(
            feed,
            media_type="text/calendar; charset=utf-8",
            # The link is a secret: it must not end up in shared caches or be sent on as a referrer.
            headers={"Cache-Control": "private, max-age=300", "Referrer-Policy": "no-referrer"},
        )

    @post(
        "/events",
        guards=[require_staff],
        status_code=HTTP_201_CREATED,
        summary="Create an event by hand (staff only, for demos)",
    )
    async def create_event(self, data: Annotated[EventRequest, Body()], db_session: DbSession) -> EventResponse:
        event_id = await events.record_event(
            db_session,
            type=data.type,
            origin=EventOrigin.STAFF,
            user_id=data.user_id,
            opportunity_id=data.opportunity_id,
            program_id=data.program_id,
            step_id=data.step_id,
            payload=data.payload,
        )
        created = await events.get_event(db_session, event_id)
        assert created is not None  # noqa: S101 - written a moment ago in this transaction
        return _event_response(created)

    @get("/events", guards=[require_staff], summary="Recent events, newest first (staff only)")
    async def list_events(
        self, db_session: DbSession, limit: Annotated[int, QueryParameter(ge=1, le=MAX_EVENTS_PAGE)] = 50
    ) -> list[EventResponse]:
        found = await events.list_events(db_session, limit=limit)
        impacts = await replanning.list_impacts(db_session, found)
        return [_event_response(event, impacts[event.id]) for event in found]

    @get(
        "/events/{event_id:uuid}",
        guards=[require_staff],
        summary="One event with what it did to the plans it touched (staff only)",
    )
    async def read_event(self, event_id: FromPath[uuid.UUID], db_session: DbSession) -> EventResponse:
        event = await events.get_event(db_session, event_id)
        if event is None:
            raise EventNotFoundError
        impacts = await replanning.list_impacts(db_session, [event])
        return _event_response(event, impacts[event.id])

    @get("/changes", summary="What has happened to the person's plan lately and what it led to, newest first")
    async def list_changes(
        self,
        request: AuthRequest,
        db_session: DbSession,
        limit: Annotated[int, QueryParameter(ge=1, le=replanning.MAX_CHANGES_PAGE)] = 20,
    ) -> list[PlanChangeResponse]:
        changes = await replanning.list_plan_changes(db_session, request.user.id, limit=limit)
        return [
            PlanChangeResponse(
                event_id=change.event.id,
                type=change.event.type,
                origin=EventOrigin(change.event.origin),
                happened_at=change.event.created_at,
                summary=change.summary,
                outcome=change.impact.outcome,
                plan_version_id=change.impact.plan_version_id,
                version_number=change.version.number if change.version else None,
                version_status=change.version.status.value if change.version else None,
                version_summary=change.version.summary if change.version else None,
                source_url=(change.version.diff or {}).get("source_url") if change.version else None,
            )
            for change in changes
        ]
