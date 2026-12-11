"""A stand-in for the catalog interface, which other work fills in.

Opportunities are real rows (other tables point at them) and are served from memory
through the same functions the catalog interface declares.
"""

import uuid
from collections.abc import Sequence

import pytest
from litestar import Litestar
from litestar.testing import AsyncTestClient
from sqlalchemy.ext.asyncio import AsyncSession

from tnavigator.modules.catalog import interface as catalog
from tnavigator.modules.catalog.infrastructure.models import OpportunityModel, OrganizationModel

type Client = AsyncTestClient[Litestar]


async def register(client: Client, email: str = "masha@example.com") -> uuid.UUID:
    """Registers a person and leaves the client signed in as them."""
    client.cookies.clear()
    response = await client.post(
        "/api/accounts/register",
        json={"email": email, "password": "correct horse battery", "age_confirmed": True, "consent": True},
    )
    assert response.status_code == 201, response.text
    return uuid.UUID(response.json()["id"])


def skill_outcome(code: str, level: int, condition: catalog.OutcomeCondition | None = None) -> catalog.Outcome:
    return _outcome(catalog.OutcomeType.SKILL, condition, skill_code=code, level=level)


def benefit_outcome(
    type_: catalog.OutcomeType,
    condition: catalog.OutcomeCondition | None = None,
    *,
    subject: str | None = None,
    points: int | None = None,
    confirm_min_score: int | None = None,
) -> catalog.Outcome:
    return _outcome(type_, condition, subject=subject, points=points, confirm_min_score=confirm_min_score)


def _outcome(
    type_: catalog.OutcomeType,
    condition: catalog.OutcomeCondition | None,
    *,
    skill_code: str | None = None,
    level: int | None = None,
    subject: str | None = None,
    points: int | None = None,
    confirm_min_score: int | None = None,
) -> catalog.Outcome:
    return catalog.Outcome(
        id=uuid.uuid4(),
        type=type_,
        condition=condition,
        confirm_min_score=confirm_min_score,
        skill_code=skill_code,
        level=level,
        program_id=None,
        subject=subject,
        points=points,
        next_opportunity_id=None,
    )


class FakeCatalog:
    def __init__(self) -> None:
        self.opportunities: dict[uuid.UUID, catalog.Opportunity] = {}

    def install(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(catalog, "get_opportunities", self.get_opportunities)

    async def add(
        self,
        session: AsyncSession,
        title: str = "Олимпиада «Высшая проба» по информатике",
        outcomes: Sequence[catalog.Outcome] = (),
    ) -> catalog.Opportunity:
        organization = OrganizationModel(name="ВШЭ", kind=catalog.OrganizationKind.UNIVERSITY.value)
        session.add(organization)
        await session.flush()
        row = OpportunityModel(
            organization_id=organization.id,
            kind=catalog.OpportunityKind.OLYMPIAD.value,
            title=title,
            status=catalog.OpportunityStatus.PUBLISHED.value,
        )
        session.add(row)
        await session.commit()
        opportunity = catalog.Opportunity(
            id=row.id,
            organization_id=organization.id,
            organization_name=organization.name,
            kind=catalog.OpportunityKind.OLYMPIAD,
            title=title,
            url=None,
            audience_track=None,
            grade_min=None,
            grade_max=None,
            format=None,
            price=None,
            hours_total=None,
            hours_per_week=None,
            starts_on=None,
            deadline_on=None,
            ends_on=None,
            status=catalog.OpportunityStatus.PUBLISHED,
            is_stale=False,
            verified_at=None,
            requirements=(),
            outcomes=tuple(outcomes),
        )
        self.opportunities[row.id] = opportunity
        return opportunity

    async def get_opportunities(self, session: AsyncSession, ids: Sequence[uuid.UUID]) -> list[catalog.Opportunity]:
        return [self.opportunities[item] for item in ids if item in self.opportunities]
