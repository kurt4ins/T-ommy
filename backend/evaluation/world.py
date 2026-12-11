"""The world an evaluation run happens in: a clean database, a catalog, a fixed "today" and simulated people.

People act the way the frontend does, over the HTTP API of the real application, each with their
own session token. Facts for the checks are read through the modules' public interfaces.
"""

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, date, datetime, time
from typing import Any

from litestar import Litestar
from litestar.testing import AsyncTestClient
from sqlalchemy import text, update
from sqlalchemy.ext.asyncio import AsyncSession

from evaluation.dataset import CatalogMode, GoalSpec, PersonSpec, load_catalog_supplement
from tnavigator.config import get_settings
from tnavigator.db import get_engine, session_scope
from tnavigator.models import Base
from tnavigator.modules.accompaniment.application import events as event_scenarios
from tnavigator.modules.accounts.infrastructure.models import UserModel
from tnavigator.modules.catalog import interface as catalog
from tnavigator.modules.catalog.application import seed
from tnavigator.modules.planning.application import clock

TODAY = date(2026, 9, 1)
"""The day every run happens on: the start of the school year the data set was verified for."""

SESSION_COOKIE = "tnav_session"
PASSWORD = "evaluation-only-password"  # noqa: S105 - synthetic people in a throwaway database
ALLOWED_DATABASE_SUFFIXES = ("_eval", "_test")

type Client = AsyncTestClient[Litestar]


class WorldError(RuntimeError):
    """The application answered something the evaluation cannot go on with."""


class _Calendar:
    """The run's own "today". Planning reads the date from one place, and the run points it here."""

    day: date = TODAY


def set_today(day: date) -> None:
    """Moves the calendar, for example past a deadline nobody marked."""
    _Calendar.day = day


@contextmanager
def frozen_today(day: date) -> Iterator[None]:
    """Fixes planning's date for the time of the run, so that the numbers do not depend on when it is started."""
    real_today, real_now = clock.today, clock.now
    set_today(day)
    clock.today = lambda: _Calendar.day
    clock.now = lambda: datetime.combine(_Calendar.day, time(9, 0), tzinfo=UTC)
    try:
        yield
    finally:
        clock.today, clock.now = real_today, real_now


async def reset_database() -> None:
    """Empties every table. Refuses to touch a database that is not meant to be wiped."""
    name = get_settings().database_url.rsplit("/", 1)[-1]
    if not name.endswith(ALLOWED_DATABASE_SUFFIXES):
        raise WorldError(f"Refusing to wipe database {name!r}: its name must end with _eval or _test")
    tables = ", ".join(f'"{table.name}"' for table in Base.metadata.sorted_tables)
    async with get_engine().begin() as connection:
        await connection.execute(text(f"TRUNCATE {tables} CASCADE"))


@dataclass(frozen=True, slots=True)
class CatalogIndex:
    """Names of the data set to ids of this run's database."""

    programs: dict[tuple[str, str], uuid.UUID]
    opportunities: dict[str, uuid.UUID]

    def program(self, organization: str, name: str) -> uuid.UUID:
        return self.programs[organization, name]

    def opportunity(self, title: str) -> uuid.UUID:
        return self.opportunities[title]


async def load_catalog(mode: CatalogMode) -> CatalogIndex:
    async with session_scope() as session:
        await catalog.load_fixture_catalog(session)
        if mode is CatalogMode.EXTENDED:
            await seed.seed_fixtures(session, load_catalog_supplement())
    async with session_scope() as session:
        return await read_catalog_index(session)


async def read_catalog_index(session: AsyncSession) -> CatalogIndex:
    programs = await catalog.search_programs(session, limit=500)
    opportunities = await catalog.search_opportunities(session, catalog.OpportunityFilter(), limit=500)
    return CatalogIndex(
        programs={(p.organization_name, p.name): p.id for p in programs},
        opportunities={o.title: o.id for o in opportunities},
    )


async def drain_events(limit: int = 20) -> int:
    """Does the worker's job until no recorded event is left waiting. Returns how many were processed."""
    from tnavigator.modules.accompaniment.infrastructure import tasks  # noqa: PLC0415 - registers the rebuild

    processed = 0
    for _ in range(limit):
        waiting: list[str] = []

        async def collect(topic: str, payload: dict[str, Any], waiting: list[str] = waiting) -> None:
            waiting.append(str(payload["event_id"]))

        async with session_scope() as session:
            await event_scenarios.dispatch_outbox(session, collect, datetime.now(UTC))
        if not waiting:
            return processed
        for event_id in waiting:
            async with session_scope() as session:
                processed += await event_scenarios.process_event(session, uuid.UUID(event_id), datetime.now(UTC))
        del tasks
    raise WorldError("Events keep producing events: the queue did not drain")


class Person:
    """One synthetic person acting through the HTTP API."""

    def __init__(self, client: Client, spec: PersonSpec, index: CatalogIndex) -> None:
        self.client = client
        self.spec = spec
        self.index = index
        self.user_id = uuid.UUID(int=0)
        self.requests = 0
        """How many requests the person has sent: the number of actions it took to get somewhere."""
        self._token = ""

    async def call(self, method: str, path: str, *, expect: tuple[int, ...] = (200, 201), **kwargs: Any) -> Any:
        self.client.cookies.clear()
        self.requests += 1
        headers = {"Authorization": f"Bearer {self._token}"} if self._token else {}
        response = await self.client.request(method, path, headers=headers, **kwargs)
        if response.status_code not in expect:
            raise WorldError(f"{self.spec.id}: {method} {path} answered {response.status_code}: {response.text}")
        return response.json() if response.content else None

    async def try_call(self, method: str, path: str, **kwargs: Any) -> tuple[int, Any]:
        self.client.cookies.clear()
        self.requests += 1
        response = await self.client.request(method, path, headers={"Authorization": f"Bearer {self._token}"}, **kwargs)
        return response.status_code, (response.json() if response.content else None)

    async def register(self) -> None:
        self.client.cookies.clear()
        self.requests += 1
        response = await self.client.post(
            "/api/accounts/register",
            json={
                "email": f"{self.spec.id}@eval.example",
                "password": PASSWORD,
                "age_confirmed": True,
                "consent": True,
            },
        )
        if response.status_code != 201:  # noqa: PLR2004
            raise WorldError(f"{self.spec.id}: registration answered {response.status_code}: {response.text}")
        self.user_id = uuid.UUID(response.json()["id"])
        self._token = response.cookies[SESSION_COOKIE]

    async def onboard(self) -> None:
        """Registration and everything the person tells about themselves before the goal."""
        await self.register()
        await self.call("PUT", "/api/profile", json=self.spec.answers)
        for code, level in self.spec.skills.items():
            await self.call(
                "POST", "/api/profile/skills/answers", json={"skill_code": code, "min_level": level, "answer": True}
            )
        for score in self.spec.exam_scores:
            await self.call("POST", "/api/profile/exam-scores", json=score)
        for achievement in self.spec.achievements:
            await self.call(
                "POST",
                "/api/profile/achievements",
                json={
                    "opportunity_id": str(self.index.opportunity(achievement["opportunity"])),
                    "result": achievement["result"],
                },
            )
        for reaction, titles in (("like", self.spec.likes), ("dislike", self.spec.dislikes)):
            for title in titles:
                await self.call(
                    "PUT", f"/api/profile/reactions/{self.index.opportunity(title)}", json={"reaction": reaction}
                )

    def goal_body(self, goal: GoalSpec | None = None) -> dict[str, Any]:
        goal = goal or self.spec.goal
        return {
            "type": goal.type,
            "title": goal.title,
            "funding": goal.funding,
            "program_ids": [str(self.index.program(organization, name)) for organization, name in goal.programs],
            "opportunity_ids": [str(self.index.opportunity(title)) for title in goal.opportunities],
        }

    async def set_goal(self) -> dict[str, Any]:
        goal: dict[str, Any] = await self.call("POST", "/api/planning/goal", json=self.goal_body())
        return goal

    async def propose(self) -> dict[str, Any]:
        proposals: dict[str, Any] = await self.call("POST", "/api/planning/plan/versions", json={})
        return proposals

    async def accept(self, version: dict[str, Any], based_on_number: int | None) -> tuple[int, Any]:
        return await self.try_call(
            "POST", f"/api/planning/plan/versions/{version['id']}/accept", json={"based_on_number": based_on_number}
        )

    async def plan(self) -> dict[str, Any]:
        plan: dict[str, Any] = await self.call("GET", "/api/planning/plan")
        return plan

    async def mark_step(self, step_id: str, status: str, **extra: Any) -> None:
        await self.call("POST", f"/api/planning/steps/{step_id}/status", json={"status": status, **extra})


async def make_staff(user_id: uuid.UUID) -> None:
    async with session_scope() as session:
        await session.execute(update(UserModel).where(UserModel.id == user_id).values(is_staff=True))
