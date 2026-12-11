"""The whole way on the real modules: the hand-verified catalog, the real profile and real events."""

import uuid
from datetime import UTC, date, datetime

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from tests.planning.conftest import Client, accept, by_title, propose, register
from tnavigator.modules.accompaniment.infrastructure.models import EventModel
from tnavigator.modules.catalog import interface as catalog
from tnavigator.modules.planning import interface as planning
from tnavigator.modules.planning.application import clock
from tnavigator.modules.profile import interface as profile

ANSWERS = {
    "track": "school",
    "grade": 10,
    "region": "Москва",
    "hours_per_week": 8,
    "paid_prep": False,
    "paid_tuition": True,
}


@pytest.fixture
async def real_catalog(db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch) -> None:
    await catalog.load_fixture_catalog(db_session)
    await db_session.commit()
    # Registration for the olympiads of the data set closes on 25 September 2026.
    monkeypatch.setattr(clock, "today", lambda: date(2026, 9, 1))
    monkeypatch.setattr(clock, "now", lambda: datetime(2026, 9, 1, 9, 0, tzinfo=UTC))


async def program_id(session: AsyncSession, university: str, name: str) -> uuid.UUID:
    found = [p for p in await catalog.search_programs(session, text=name) if university in p.organization_name]
    return next(p.id for p in found if p.name == name)


async def test_schoolgirl_goes_from_a_goal_to_a_result_on_the_real_catalog(
    client: Client, real_catalog: None, db_session: AsyncSession
) -> None:
    user_id = await register(client)
    await client.put("/api/profile", json=ANSWERS)
    hse = await program_id(db_session, "ВШЭ", "Программная инженерия")
    itmo = await program_id(db_session, "ИТМО", "Компьютерные технологии")

    # A goal with programs of two universities.
    created = await client.post(
        "/api/planning/goal",
        json={"type": "university", "title": "Поступить на программирование", "program_ids": [str(hse), str(itmo)]},
    )
    assert created.status_code == 201, created.text
    variants = [v["id"] for v in created.json()["variants"]]

    # The catalog has no exam courses, so every subject is prepared for on one's own. «Высшая проба» is tied
    # to the HSE program by the university's own document, so the routes through the olympiad are built too.
    proposals = await propose(client)
    assert [v["strategy"] for v in proposals["versions"]] == ["exams", "olympiads", "combined"]
    assert proposals["skipped"] == []
    assert set(by_title(proposals["versions"][1])) == {"Олимпиада «Высшая проба»: информатика"}
    exams = proposals["versions"][0]
    assert set(by_title(exams)) == {
        "Подготовка к экзамену: информатика",
        "Подготовка к экзамену: математика",
        "Подготовка к экзамену: русский язык",
    }
    # Every step works for both universities: these are the shared nodes.
    assert all(set(step["serves_variant_ids"]) == set(variants) for step in exams["steps"])
    assert exams["metrics"]["shared_step_share"] == 1.0
    # The rules of the admission year are not published yet, so the route is conditional and says why.
    assert exams["feasibility"] == "conditional"
    assert len(exams["metrics"]["unconfirmed_facts"]) == 2

    # Before any score the total is unknown, and nobody pretends otherwise.
    before = (await client.get("/api/planning/admission")).json()["variants"]
    assert [v["result"]["total"] for v in before] == [None, None]

    await accept(client, exams)
    math = by_title(exams)["Подготовка к экзамену: математика"]
    done = await client.post(f"/api/planning/steps/{math['id']}/status", json={"status": "done", "feedback": "hard"})
    assert done.status_code == 200, done.text

    # The finished step is in the profile and is told to accompaniment as one event.
    achievements = await profile.get_achievements(db_session, user_id)
    assert [(a.title, a.result.value) for a in achievements] == [("Подготовка к экзамену: математика", "participant")]
    events = list(await db_session.scalars(select(EventModel).where(EventModel.type == "step_result")))
    assert [(e.user_id, str(e.step_id)) for e in events] == [(user_id, math["id"])]

    # Scores from the profile turn into a total and a gap to last year's passing score, budget and paid apart.
    for subject, score in (("math", 90), ("informatics", 85), ("russian", 80)):
        saved = await client.post(
            "/api/profile/exam-scores", json={"subject": subject, "score": score, "kind": "predicted"}
        )
        assert saved.status_code == 201, saved.text
    hse_result = (await client.get("/api/planning/admission")).json()["variants"][0]["result"]
    assert hse_result["total"] == 255
    assert {c["funding"]: (c["verdict"], c["gap"]) for c in hse_result["comparisons"]} == {
        "budget": ("fails", -42),
        "paid": ("passes", 34),
    }

    # "What if informatics were 10 points higher": the gap moves, nothing is stored.
    what_if = await client.post("/api/planning/what-if", json={"subject": "informatics", "delta": 10})
    assert what_if.status_code == 200, what_if.text


async def test_college_student_gets_a_route_to_an_internship_with_the_missing_skills_named(
    client: Client, real_catalog: None, db_session: AsyncSession
) -> None:
    """The internship of the verified data set has no deadline and asks for skills no record gives in full."""
    await register(client)
    await client.put("/api/profile", json={**ANSWERS, "track": "spo", "grade": 3, "region": "Казань"})
    found = await catalog.search_opportunities(db_session, catalog.OpportunityFilter())
    internship = next(o for o in found if o.kind is catalog.OpportunityKind.INTERNSHIP)
    created = await client.post(
        "/api/planning/goal",
        json={"type": "internship", "title": "Стажировка в Яндексе", "opportunity_id": str(internship.id)},
    )
    variant = created.json()["variants"][0]["id"]

    proposals = await propose(client)

    assert proposals["skipped"] == []
    route = proposals["versions"][0]
    steps = by_title(route)
    assert set(steps) == {"Яндекс Лицей: самостоятельные онлайн-курсы", "Стажировка в Яндексе"}
    course, target = steps["Яндекс Лицей: самостоятельные онлайн-курсы"], steps["Стажировка в Яндексе"]
    # The course that brings the person closest comes first, then the application itself.
    assert course["week_end"] < target["week_start"]
    assert {(e["from_step_id"], e["to_step_id"]) for e in route["edges"]} == {(course["id"], target["id"])}
    assert target["deadline_on"] is None
    # What the catalog cannot give is said plainly, and the route is conditional because of it.
    assert route["feasibility"] == "conditional"
    assert route["metrics"]["uncovered"] == [
        {"kind": "skill", "variant_id": variant, "subject": "algorithms", "level": 2},
        {"kind": "skill", "variant_id": variant, "subject": "programming", "level": 2},
    ]
    assert "Стажировка в Яндексе: Срок неизвестен" in route["metrics"]["unconfirmed_facts"]
    no_algorithms = "В каталоге сейчас нет открытого шага, который даёт навык «Алгоритмы и структуры данных»"
    assert f"Стажировка в Яндексе: {no_algorithms} (уверенный уровень)" in route["metrics"]["unconfirmed_facts"]
    # Hours the catalog does not know are shown as unknown, for the internship too.
    assert set(route["metrics"]["hours_unknown"]) == {course["id"], target["id"]}
    accepted = await accept(client, route)
    assert accepted["status"] == "accepted"
    assert (await client.get(f"/api/planning/plan/versions/{route['id']}/validation")).json() == []


async def test_route_through_olympiads_is_skipped_with_a_reason_when_their_registration_is_over(
    client: Client, real_catalog: None, db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(clock, "today", lambda: date(2026, 12, 11))  # registration closed on 22 September
    await register(client)
    await client.put("/api/profile", json=ANSWERS)
    hse = await program_id(db_session, "ВШЭ", "Программная инженерия")
    itmo = await program_id(db_session, "ИТМО", "Компьютерные технологии")
    await client.post(
        "/api/planning/goal", json={"type": "university", "title": "Поступить", "program_ids": [str(hse), str(itmo)]}
    )

    proposals = await propose(client)

    assert [v["strategy"] for v in proposals["versions"]] == ["exams"]
    assert [(s["strategy"], s["reason"], s["message"]) for s in proposals["skipped"]] == [
        ("olympiads", "empty", "В каталоге сейчас нет подходящих и открытых шагов для этого пути"),
        ("combined", "duplicate", "Этот путь совпадает с другим маршрутом из списка"),
    ]


async def test_turned_down_application_keeps_the_goal_the_preparation_and_the_history(
    client: Client, real_catalog: None, db_session: AsyncSession
) -> None:
    """The second acceptance scenario on the verified catalog: "did not pass the selection"."""
    user_id = await register(client)
    await client.put("/api/profile", json={**ANSWERS, "track": "spo", "grade": 3, "region": "Казань"})
    found = await catalog.search_opportunities(db_session, catalog.OpportunityFilter())
    internship = next(o for o in found if o.kind is catalog.OpportunityKind.INTERNSHIP)
    await client.post(
        "/api/planning/goal",
        json={"type": "internship", "title": "Стажировка в Яндексе", "opportunity_id": str(internship.id)},
    )
    route = (await propose(client))["versions"][0]
    await accept(client, route)
    target = by_title(route)["Стажировка в Яндексе"]
    failed = await client.post(f"/api/planning/steps/{target['id']}/status", json={"status": "failed"})
    assert failed.status_code == 200, failed.text

    outcome = await planning.replan(
        db_session,
        await plan_id_of(db_session, user_id),
        planning.ReplanEvent("step_result", step_id=uuid.UUID(target["id"])),
    )
    await db_session.commit()

    version = outcome.version
    assert outcome.resolution is planning.ReplanResolution.PROPOSED
    assert version is not None
    # The route is not empty: the course still leads to the goal, the failed attempt stays in the history.
    assert {s.title: s.status.value for s in version.steps} == {
        "Яндекс Лицей: самостоятельные онлайн-курсы": "planned",
        "Стажировка в Яндексе": "failed",
    }
    assert version.diff is not None
    assert [c["kind"] for c in version.diff["changed"]] == []
    nothing_to_apply_to = (
        "Здесь не получилось. Других подходящих вариантов в каталоге сейчас нет: "
        "они появятся при обновлении каталога, а подготовка остаётся в плане"
    )
    assert version.summary is not None
    assert nothing_to_apply_to in version.summary
    assert version.metrics is not None
    assert f"Стажировка в Яндексе: {nothing_to_apply_to}" in version.metrics["unconfirmed_facts"]
    assert version.feasibility is planning.Feasibility.CONDITIONAL
    goal = await planning.get_active_goal(db_session, user_id)
    assert goal is not None
    assert [v.opportunity_id for v in goal.variants] == [internship.id]  # the goal is still there
    accepted = await client.post(f"/api/planning/plan/versions/{version.id}/accept", json={"based_on_number": 1})
    assert accepted.status_code == 200, accepted.text


async def plan_id_of(session: AsyncSession, user_id: uuid.UUID) -> uuid.UUID:
    version = await planning.get_accepted_version(session, user_id)
    assert version is not None
    return version.plan_id
