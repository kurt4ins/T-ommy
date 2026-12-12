"""The whole way on the real modules: the hand-verified catalog, the real profile and real events."""

import uuid
from datetime import UTC, date, datetime

import pytest
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from tests.planning.conftest import Client, accept, by_title, propose, register
from tnavigator.modules.accompaniment.infrastructure.models import EventModel
from tnavigator.modules.catalog import interface as catalog
from tnavigator.modules.catalog.infrastructure.models import OpportunityModel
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


async def test_college_student_gets_a_route_to_an_internship_through_the_courses_that_give_its_skills(
    client: Client, real_catalog: None, db_session: AsyncSession
) -> None:
    """The internship of the verified data set has no deadline; the Lyceum courses give the skills it asks for."""
    await register(client)
    await client.put("/api/profile", json={**ANSWERS, "track": "spo", "grade": 3, "region": "Казань"})
    found = await catalog.search_opportunities(db_session, catalog.OpportunityFilter())
    internship = next(o for o in found if o.title == "Стажировка в Яндексе")
    created = await client.post(
        "/api/planning/goal",
        json={"type": "internship", "title": "Стажировка в Яндексе", "opportunity_id": str(internship.id)},
    )
    assert created.status_code == 201, created.text

    proposals = await propose(client)

    assert proposals["skipped"] == []
    route = proposals["versions"][0]
    steps = by_title(route)
    assert set(steps) == {
        "Яндекс Лицей: C++: основы",
        "Яндекс Лицей: Python: основы",
        "Яндекс Лицей: Алгоритмы и структуры данных",
        "Яндекс Лицей: Промышленное программирование на Python",
        "Стажировка в Яндексе",
    }
    target = steps["Стажировка в Яндексе"]
    # Each course comes after the one that opens it, and the application comes last.
    titles = {s["id"]: s["title"] for s in route["steps"]}
    assert {(titles[e["from_step_id"]], titles[e["to_step_id"]]) for e in route["edges"]} == {
        ("Яндекс Лицей: C++: основы", "Яндекс Лицей: Алгоритмы и структуры данных"),
        ("Яндекс Лицей: Python: основы", "Яндекс Лицей: Промышленное программирование на Python"),
        ("Яндекс Лицей: Алгоритмы и структуры данных", "Стажировка в Яндексе"),
        ("Яндекс Лицей: Промышленное программирование на Python", "Стажировка в Яндексе"),
    }
    assert all(s["week_end"] < target["week_start"] for s in route["steps"] if s["id"] != target["id"])
    assert target["deadline_on"] is None
    # Every skill the internship asks for is given by a step; the route is conditional only because of dates.
    assert route["metrics"]["uncovered"] == []
    assert route["feasibility"] == "conditional"
    assert "Стажировка в Яндексе: Срок неизвестен" in route["metrics"]["unconfirmed_facts"]
    accepted = await accept(client, route)
    assert accepted["status"] == "accepted"
    assert (await client.get(f"/api/planning/plan/versions/{route['id']}/validation")).json() == []


async def test_internship_whose_skill_no_record_gives_still_gets_a_route_with_the_gap_named(
    client: Client, real_catalog: None, db_session: AsyncSession
) -> None:
    """The testing internship asks for a skill that nothing in the verified data set gives."""
    await register(client)
    await client.put("/api/profile", json={**ANSWERS, "track": "spo", "grade": 3, "region": "Казань"})
    found = await catalog.search_opportunities(db_session, catalog.OpportunityFilter())
    internship = next(o for o in found if o.title == "Стажировка в Яндексе: тестирование")
    created = await client.post(
        "/api/planning/goal",
        json={"type": "internship", "title": internship.title, "opportunity_id": str(internship.id)},
    )
    variant = created.json()["variants"][0]["id"]

    proposals = await propose(client)

    assert proposals["skipped"] == []
    route = proposals["versions"][0]
    assert internship.title in by_title(route)
    # What the catalog cannot give is said plainly, and the route is conditional because of it.
    assert route["feasibility"] == "conditional"
    assert route["metrics"]["uncovered"] == [{"kind": "skill", "variant_id": variant, "subject": "testing", "level": 1}]
    no_testing = "В каталоге сейчас нет открытого шага, который даёт навык «Тестирование» (начальный уровень)"
    assert f"{internship.title}: {no_testing}" in route["metrics"]["unconfirmed_facts"]
    accepted = await accept(client, route)
    assert accepted["status"] == "accepted"
    assert (await client.get(f"/api/planning/plan/versions/{route['id']}/validation")).json() == []


async def test_route_through_olympiads_is_skipped_with_a_reason_in_the_last_grade_when_registration_is_over(
    client: Client, real_catalog: None, db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(clock, "today", lambda: date(2026, 12, 11))  # registration closed on 22 September
    await register(client)
    await client.put("/api/profile", json={**ANSWERS, "grade": 11})  # no next season before the admission
    hse = await program_id(db_session, "ВШЭ", "Программная инженерия")
    itmo = await program_id(db_session, "ИТМО", "Компьютерные технологии")
    await client.post(
        "/api/planning/goal", json={"type": "university", "title": "Поступить", "program_ids": [str(hse), str(itmo)]}
    )

    proposals = await propose(client)

    assert [v["strategy"] for v in proposals["versions"]] == ["exams"]
    assert [(s["strategy"], s["reason"], s["message"]) for s in proposals["skipped"]] == [
        (
            "olympiads",
            "empty",
            "Олимпиады с льготами для «Программная инженерия»: регистрация уже закрыта, следующий сезон пройдёт "
            "уже после поступления: «Олимпиада «Высшая проба»: информатика» (до 22.09.2026), "
            "«Олимпиада «Высшая проба»: математика» (до 22.09.2026). "
            "Для «Компьютерные технологии» в каталоге нет олимпиад с льготами при поступлении",
        ),
        ("combined", "duplicate", "Этот путь совпадает с другим маршрутом из списка"),
    ]


OLYMPIAD = "Олимпиада «Высшая проба»: информатика"
ESTIMATE = (
    "Срок ориентировочный, по прошлому сезону: регистрация этого сезона закрыта, а даты следующего ещё не объявлены"
)


async def tenth_grader_after_the_registration(
    client: Client, db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> tuple[uuid.UUID, list[str]]:
    """A tenth-grader with two HSE programs and one of ITMO, in December: this season's registration is over."""
    monkeypatch.setattr(clock, "today", lambda: date(2026, 12, 11))
    monkeypatch.setattr(clock, "now", lambda: datetime(2026, 12, 11, 9, 0, tzinfo=UTC))
    user_id = await register(client)
    await client.put("/api/profile", json=ANSWERS)
    programs = [
        await program_id(db_session, "ВШЭ", "Программная инженерия"),
        await program_id(db_session, "ВШЭ", "Компьютерные науки и анализ данных"),
        await program_id(db_session, "ИТМО", "Компьютерные технологии"),
    ]
    created = await client.post(
        "/api/planning/goal",
        json={"type": "university", "title": "Поступить", "program_ids": [str(p) for p in programs]},
    )
    assert created.status_code == 201, created.text
    return user_id, [v["id"] for v in created.json()["variants"]]


async def test_tenth_grader_gets_the_olympiad_of_the_next_season_as_a_shared_step_with_an_estimated_date(
    client: Client, real_catalog: None, db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, variants = await tenth_grader_after_the_registration(client, db_session, monkeypatch)

    proposals = await propose(client)

    assert [v["strategy"] for v in proposals["versions"]] == ["exams", "olympiads", "combined"]
    assert proposals["skipped"] == []
    through_olympiads = proposals["versions"][1]
    assert set(by_title(through_olympiads)) == {OLYMPIAD}
    step = by_title(through_olympiads)[OLYMPIAD]
    # One olympiad gives admission without exams to both HSE programs: a shared node, ahead of the rest.
    assert set(step["serves_variant_ids"]) == set(variants[:2])
    assert step["deadline_on"] == "2027-09-22"  # last season's 22 September plus a year
    assert through_olympiads["feasibility"] == "conditional"
    notes = [f for f in through_olympiads["metrics"]["unconfirmed_fact_details"] if f["title"] == OLYMPIAD]
    assert [(f["kind"], f["detail"]) for f in notes] == [("deadline", ESTIMATE)]
    combined = by_title(proposals["versions"][2])
    # Priority goes by the number of programs a step serves: two here, against one for a step of one program.
    assert (combined[OLYMPIAD]["priority"], len(combined[OLYMPIAD]["serves_variant_ids"])) == (20, 2)


async def test_real_date_from_the_sources_replaces_the_estimate_and_removes_the_note(
    client: Client, real_catalog: None, db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    user_id, _ = await tenth_grader_after_the_registration(client, db_session, monkeypatch)
    route = (await propose(client))["versions"][1]
    await accept(client, route)
    olympiad = by_title(route)[OLYMPIAD]

    # The collector finds the dates of the new season and the catalog's record changes.
    await db_session.execute(
        update(OpportunityModel)
        .where(OpportunityModel.id == uuid.UUID(olympiad["opportunity_id"]))
        .values(starts_on=date(2027, 10, 1), deadline_on=date(2027, 9, 28), ends_on=date(2028, 2, 20))
    )
    await db_session.commit()
    outcome = await planning.replan(
        db_session,
        await plan_id_of(db_session, user_id),
        planning.ReplanEvent("deadline_moved", opportunity_id=uuid.UUID(olympiad["opportunity_id"])),
    )
    await db_session.commit()

    version = outcome.version
    assert version is not None
    assert outcome.resolution is planning.ReplanResolution.AUTO_APPLIED
    assert {s.title: s.deadline_on for s in version.steps} == {OLYMPIAD: date(2027, 9, 28)}
    assert version.metrics is not None
    assert [f for f in version.metrics["unconfirmed_fact_details"] if f["title"] == OLYMPIAD] == []


async def test_turned_down_application_keeps_the_goal_the_preparation_and_the_history(
    client: Client, real_catalog: None, db_session: AsyncSession
) -> None:
    """The second acceptance scenario on the verified catalog: "did not pass the selection"."""
    user_id = await register(client)
    await client.put("/api/profile", json={**ANSWERS, "track": "spo", "grade": 3, "region": "Казань"})
    found = await catalog.search_opportunities(db_session, catalog.OpportunityFilter())
    internship = next(o for o in found if o.title == "Стажировка в Яндексе")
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
    # The preparation stays in the plan, the failed attempt stays in the history.
    assert {s.title: s.status.value for s in version.steps} == {
        "Яндекс Лицей: C++: основы": "planned",
        "Яндекс Лицей: Python: основы": "planned",
        "Яндекс Лицей: Алгоритмы и структуры данных": "planned",
        "Яндекс Лицей: Промышленное программирование на Python": "planned",
        "Стажировка в Яндексе": "failed",
    }
    assert version.diff is not None
    assert [c["kind"] for c in version.diff["changed"]] == []
    # The catalog has other internships, and the person is told which ones.
    somewhere_else = (
        "Здесь не получилось. В каталоге есть другие варианты: «Стажировка в Яндексе: аналитика данных», "
        "«Стажировка в Яндексе: бэкенд-разработка», «Стажировка в Яндексе: тестирование». "
        "Добавь их в цель, и маршрут их учтёт"
    )
    assert version.summary is not None
    assert somewhere_else in version.summary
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
