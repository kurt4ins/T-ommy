"""The planning module on a real database, with the neighbouring modules replaced by hand-built fakes.

Catalog, profile and accompaniment are developed in parallel, so their interface functions are
replaced here: the catalog and the profile answer from memory, events are written to the real
``events`` table. Rows that planning's foreign keys point at are inserted into the real tables.
"""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime
from typing import Any

import pytest
from litestar import Litestar
from litestar.testing import AsyncTestClient
from sqlalchemy import insert
from sqlalchemy.ext.asyncio import AsyncSession

from tests.planning import world
from tnavigator.db import get_sessionmaker
from tnavigator.models import accompaniment as accompaniment_models
from tnavigator.models import accounts as accounts_models
from tnavigator.models import catalog as catalog_models
from tnavigator.modules.accompaniment import interface as accompaniment
from tnavigator.modules.catalog import interface as catalog
from tnavigator.modules.planning.application import clock
from tnavigator.modules.profile import interface as profile

type Client = AsyncTestClient[Litestar]


@dataclass
class FakeCatalog:
    programs: dict[uuid.UUID, tuple[catalog.Program, list[catalog.AdmissionStat], list[catalog.ExamRequirement]]]
    opportunities: dict[uuid.UUID, catalog.Opportunity]

    def change(self, name: str, **changes: Any) -> None:
        """Edits an opportunity the way a fresh crawl would."""
        self.opportunities[world.uid(name)] = replace(self.opportunities[world.uid(name)], **changes)

    async def get_programs(self, _: AsyncSession, ids: Sequence[uuid.UUID]) -> list[catalog.Program]:
        return [self.programs[i][0] for i in ids if i in self.programs]

    async def get_admission_stats(self, _: AsyncSession, program_id: uuid.UUID) -> list[catalog.AdmissionStat]:
        return self.programs[program_id][1]

    async def get_exam_requirements(self, _: AsyncSession, program_id: uuid.UUID) -> list[catalog.ExamRequirement]:
        return self.programs[program_id][2]

    async def get_opportunities(self, _: AsyncSession, ids: Sequence[uuid.UUID]) -> list[catalog.Opportunity]:
        return [self.opportunities[i] for i in ids if i in self.opportunities]

    async def search_opportunities(
        self, _: AsyncSession, filter_: catalog.OpportunityFilter, *, limit: int = 50
    ) -> list[catalog.Opportunity]:
        return [o for o in self.opportunities.values() if o.status in filter_.statuses][:limit]


@dataclass
class FakeProfile:
    answers: dict[uuid.UUID, profile.Profile] = field(default_factory=dict)
    skills: dict[str, int] = field(default_factory=dict)
    scores: list[profile.ExamScore] = field(default_factory=list)
    achievements: list[profile.Achievement] = field(default_factory=list)
    reactions: dict[uuid.UUID, profile.Reaction] = field(default_factory=dict)
    recorded_steps: list[dict[str, Any]] = field(default_factory=list)
    feedback: list[dict[str, Any]] = field(default_factory=list)

    def onboard(self, user_id: uuid.UUID, **answers: Any) -> None:
        self.answers[user_id] = replace(world.answers(**answers), user_id=user_id)

    async def get_profile(self, _: AsyncSession, user_id: uuid.UUID) -> profile.Profile | None:
        return self.answers.get(user_id)

    async def get_skill_levels(self, _: AsyncSession, __: uuid.UUID) -> dict[str, int]:
        return dict(self.skills)

    async def get_exam_scores(self, _: AsyncSession, __: uuid.UUID) -> list[profile.ExamScore]:
        return list(self.scores)

    async def get_achievements(self, _: AsyncSession, __: uuid.UUID) -> list[profile.Achievement]:
        return list(self.achievements)

    async def get_feed_reactions(self, _: AsyncSession, __: uuid.UUID) -> dict[uuid.UUID, profile.Reaction]:
        return dict(self.reactions)

    async def record_step_result(self, _: AsyncSession, user_id: uuid.UUID, **kwargs: Any) -> None:
        self.recorded_steps.append({"user_id": user_id, **kwargs})

    async def apply_step_feedback(self, _: AsyncSession, user_id: uuid.UUID, **kwargs: Any) -> None:
        self.feedback.append({"user_id": user_id, **kwargs})


@dataclass
class FakeEvents:
    recorded: list[dict[str, Any]] = field(default_factory=list)

    async def record_event(self, session: AsyncSession, **kwargs: Any) -> uuid.UUID:
        event_id = uuid.uuid4()
        values = {**kwargs, "payload": kwargs.get("payload") or {}, "type": str(kwargs["type"])}
        await session.execute(insert(accompaniment_models.EventModel).values(id=event_id, **values))
        self.recorded.append({"id": event_id, **kwargs})
        return event_id


@dataclass
class Neighbours:
    catalog: FakeCatalog
    profile: FakeProfile
    events: FakeEvents


async def _insert_catalog_rows(fake: FakeCatalog) -> None:
    """Rows the planning tables refer to. Their content comes from the fake, only the ids matter here."""
    programs = [p for p, _, _ in fake.programs.values()]
    opportunities = list(fake.opportunities.values())
    organizations = {p.organization_id for p in programs} | {o.organization_id for o in opportunities}
    async with get_sessionmaker()() as session:
        await session.execute(
            insert(catalog_models.OrganizationModel),
            [{"id": i, "name": str(i), "kind": "platform"} for i in organizations],
        )
        await session.execute(
            insert(catalog_models.ProgramModel),
            [{"id": p.id, "organization_id": p.organization_id, "name": p.name, "level": p.level} for p in programs],
        )
        await session.execute(
            insert(catalog_models.OpportunityModel),
            [
                {"id": o.id, "organization_id": o.organization_id, "kind": o.kind.value, "title": o.title}
                for o in opportunities
            ],
        )
        await session.execute(
            insert(catalog_models.OpportunityOutcomeModel),
            [
                {"id": outcome.id, "opportunity_id": o.id, "type": outcome.type.value}
                for o in opportunities
                for outcome in o.outcomes
            ],
        )
        await session.commit()


@pytest.fixture
async def neighbours(monkeypatch: pytest.MonkeyPatch) -> Neighbours:
    """The hand-built catalog, an empty profile and an event recorder in place of the three modules."""
    programs = dict(world.PROGRAMS)
    # Enough universities and programs to reach the limits of a goal.
    for university in ("u5", "u6"):
        programs[f"{university}_p1"] = (world.program(f"{university}_p1", world.uid(university)), [], [])
    for number in range(2, 6):
        programs[f"hse_p{number}"] = (world.program(f"hse_p{number}", world.HSE), [], [])
    fake_catalog = FakeCatalog(
        programs={p.id: (p, stats, rules) for p, stats, rules in programs.values()},
        opportunities={o.id: o for o in world.OPPORTUNITIES},
    )
    fake_profile, fake_events = FakeProfile(), FakeEvents()
    await _insert_catalog_rows(fake_catalog)
    for name in (
        "get_programs",
        "get_admission_stats",
        "get_exam_requirements",
        "get_opportunities",
        "search_opportunities",
    ):
        monkeypatch.setattr(catalog, name, getattr(fake_catalog, name))
    for name in (
        "get_profile", "get_skill_levels", "get_exam_scores", "get_achievements", "get_feed_reactions",
        "record_step_result", "apply_step_feedback",
    ):  # fmt: skip
        monkeypatch.setattr(profile, name, getattr(fake_profile, name))
    monkeypatch.setattr(accompaniment, "record_event", fake_events.record_event)
    monkeypatch.setattr(clock, "today", lambda: world.TODAY)
    monkeypatch.setattr(clock, "now", lambda: datetime(2026, 12, 14, 9, 0, tzinfo=UTC))
    return Neighbours(fake_catalog, fake_profile, fake_events)


@pytest.fixture
def set_today(monkeypatch: pytest.MonkeyPatch) -> Any:
    def move(day: date) -> None:
        monkeypatch.setattr(clock, "today", lambda: day)

    return move


async def register(client: Client, email: str = "masha@example.com") -> uuid.UUID:
    response = await client.post(
        "/api/accounts/register",
        json={"email": email, "password": "correct horse battery", "age_confirmed": True, "consent": True},
    )
    assert response.status_code == 201, response.text
    return uuid.UUID(response.json()["id"])


@pytest.fixture
async def schoolgirl(client: Client, neighbours: Neighbours) -> uuid.UUID:
    """A signed-in tenth-grader with 14 hours a week who has finished the onboarding."""
    user_id = await register(client)
    neighbours.profile.onboard(user_id, hours=14)
    return user_id


@pytest.fixture
async def student(client: Client, neighbours: Neighbours) -> uuid.UUID:
    """A signed-in third-year college student with 10 hours a week."""
    user_id = await register(client)
    neighbours.profile.onboard(user_id, track="spo", grade=3, hours=10)
    return user_id


async def insert_user(session: AsyncSession, email: str = "other@example.com") -> uuid.UUID:
    now = datetime.now(UTC)
    user_id = uuid.uuid4()
    await session.execute(
        insert(accounts_models.UserModel).values(
            id=user_id,
            email=email,
            password_hash="x",
            age_confirmed_at=now,
            consent_at=now,
            calendar_token=str(user_id),
        )
    )
    await session.commit()
    return user_id


async def sign_in_as_someone_else(
    client: Client, neighbours: Neighbours, email: str = "petya@example.com"
) -> uuid.UUID:
    """The same browser, another person: for checking that people do not see each other's plans."""
    await client.post("/api/accounts/logout")
    user_id = await register(client, email)
    neighbours.profile.onboard(user_id)
    return user_id


FOUR_PROGRAMS = ("itmo_se", "itmo_ai", "hse_se", "mipt_ami")


async def create_university_goal(client: Client, *names: str) -> dict[str, Any]:
    response = await client.post(
        "/api/planning/goal",
        json={
            "type": "university",
            "title": "Поступить на программную инженерию",
            "program_ids": [str(world.uid(n)) for n in names or FOUR_PROGRAMS],
        },
    )
    assert response.status_code == 201, response.text
    goal: dict[str, Any] = response.json()
    return goal


async def create_internship_goal(client: Client, *names: str) -> dict[str, Any]:
    response = await client.post(
        "/api/planning/goal",
        json={
            "type": "internship",
            "title": "Стажировка разработчиком",
            "opportunity_ids": [str(world.uid(n)) for n in names or ("tbank_internship", "yandex_internship")],
        },
    )
    assert response.status_code == 201, response.text
    goal: dict[str, Any] = response.json()
    return goal


async def propose(client: Client, **body: Any) -> dict[str, Any]:
    response = await client.post("/api/planning/plan/versions", json=body)
    assert response.status_code == 201, response.text
    proposals: dict[str, Any] = response.json()
    return proposals


async def accept(client: Client, version: dict[str, Any], based_on_number: int | None = None) -> dict[str, Any]:
    response = await client.post(
        f"/api/planning/plan/versions/{version['id']}/accept", json={"based_on_number": based_on_number}
    )
    assert response.status_code == 200, response.text
    accepted: dict[str, Any] = response.json()
    return accepted


def by_title(version: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {step["title"]: step for step in version["steps"]}
