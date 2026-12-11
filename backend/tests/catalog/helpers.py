"""Stand-ins for the outside world of the crawler and builders of test data."""

import copy
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from tnavigator.modules.catalog.application.ports import ExtractionError, FetchError
from tnavigator.modules.catalog.infrastructure.models import OrganizationModel, ProgramModel, SourceModel

NOW = datetime(2026, 12, 11, 9, 0, tzinfo=UTC)
SOURCE_URL = "https://courses.example/algorithms"

PAGE = """<html><head><title>Курсы</title><script>var token = "changes-every-load";</script></head><body>
<h1>Школа анализа алгоритмов</h1>
<p>Бесплатный онлайн-курс для учеников 9–11 классов.</p>
<p>Регистрация до 15 января 2027 года.</p>
<p>Занятия с 1 февраля по 30 апреля 2027 года, 6 часов в неделю.</p>
<p>Выпускники получают сертификат.</p>
</body></html>"""


def extraction(**changes: Any) -> dict[str, Any]:
    """A model's answer for ``PAGE``: one course, every value backed by a quote."""
    item: dict[str, Any] = {
        "title": "Школа анализа алгоритмов",
        "kind": "course",
        "url": None,
        "audience_track": "school",
        "format": "online",
        "grade_min": 9,
        "grade_max": 11,
        "price": 0,
        "hours_total": None,
        "hours_per_week": 6,
        "starts_on": "2027-02-01",
        "deadline_on": "2027-01-15",
        "ends_on": "2027-04-30",
        "requirements": [
            {"type": "grade", "value": {"min": 9, "max": 11}, "quote": "для учеников 9–11 классов"},
        ],
        "outcomes": [
            {"type": "certificate", "condition": "participation", "quote": "Выпускники получают сертификат."},
            {
                "type": "skill",
                "condition": "participation",
                "skill_code": "algorithms",
                "level": 2,
                "quote": "Школа анализа алгоритмов",
            },
        ],
        "evidence": {
            "grade_min": "для учеников 9–11 классов",
            "grade_max": "для учеников 9–11 классов",
            "price": "Бесплатный онлайн-курс",
            "hours_per_week": "6 часов в неделю",
            "starts_on": "Занятия с 1 февраля по 30 апреля 2027 года",
            "deadline_on": "Регистрация до 15 января 2027 года",
            "ends_on": "Занятия с 1 февраля по 30 апреля 2027 года",
        },
    }
    evidence = changes.pop("evidence", {})
    item.update(changes)
    item["evidence"] = {**item["evidence"], **evidence}
    return {"opportunities": [item]}


class FakeFetcher:
    """Serves prepared pages. An exception in place of a page is raised."""

    def __init__(self, page: str | FetchError = PAGE) -> None:
        self.page: str | FetchError = page
        self.calls: list[str] = []

    async def fetch(self, url: str) -> str:
        self.calls.append(url)
        if isinstance(self.page, FetchError):
            raise self.page
        return self.page


class FakeExtractor:
    """Answers each run with the next prepared answer; the last one repeats."""

    def __init__(self, *answers: object) -> None:
        self.answers: list[object] = list(answers) or [extraction()]
        self.calls = 0

    async def extract(self, page_text: str, *, source_url: str, source_kind: str, organization: str) -> object:
        answer = self.answers[min(self.calls, len(self.answers) - 1)]
        self.calls += 1
        if isinstance(answer, ExtractionError):
            raise answer
        return copy.deepcopy(answer)


async def add_organization(session: AsyncSession, name: str = "Школа алгоритмов", **fields: Any) -> OrganizationModel:
    organization = OrganizationModel(name=name, kind=fields.pop("kind", "platform"), **fields)
    session.add(organization)
    await session.flush()
    return organization


async def add_source(session: AsyncSession, url: str = SOURCE_URL, kind: str = "course", **fields: Any) -> SourceModel:
    organization = await add_organization(session, name=fields.pop("organization", "Школа алгоритмов"))
    source = SourceModel(organization_id=organization.id, url=url, kind=kind, **fields)
    session.add(source)
    await session.flush()
    return source


async def add_program(session: AsyncSession, organization_id: uuid.UUID, name: str, **fields: Any) -> ProgramModel:
    program = ProgramModel(organization_id=organization_id, name=name, level=fields.pop("level", "bachelor"), **fields)
    session.add(program)
    await session.flush()
    return program


async def make_staff(session: AsyncSession, user_id: str) -> None:
    await session.execute(text("UPDATE users SET is_staff = true WHERE id = :id"), {"id": user_id})
    await session.commit()
