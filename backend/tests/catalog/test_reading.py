"""What the catalog answers to other modules and to the API, on the hand-verified data set."""

import copy
import uuid
from datetime import date
from typing import Any

from litestar import Litestar
from litestar.testing import AsyncTestClient
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from tests.catalog.conftest import Neighbours
from tnavigator.modules.catalog import interface as catalog
from tnavigator.modules.catalog.application.seed import load_seed_file, seed_catalog, seed_fixtures, seed_sources
from tnavigator.modules.catalog.infrastructure.models import (
    OpportunityModel,
    OpportunityVersionModel,
    OrganizationModel,
    ProgramModel,
    SourceModel,
)
from tnavigator.modules.profile import interface as profile

type Client = AsyncTestClient[Litestar]

TODAY = date(2026, 12, 11)


async def seeded(session: AsyncSession) -> None:
    await catalog.load_fixture_catalog(session)
    await session.commit()


async def program_named(session: AsyncSession, name: str) -> catalog.Program:
    [program] = [p for p in await catalog.search_programs(session, text=name) if p.name == name]
    return program


# Seed ------------------------------------------------------------------------------------------


async def test_seed_fills_the_catalog_and_can_be_repeated(db_session: AsyncSession) -> None:
    first = await seed_catalog(db_session)
    await db_session.commit()
    assert first == {"organizations": 13, "sources": 21, "programs": 6, "opportunities": 17, "updated": 0}

    second = await seed_catalog(db_session)
    await db_session.commit()
    assert second == {"organizations": 0, "sources": 0, "programs": 0, "opportunities": 0, "updated": 0}
    assert len(list(await db_session.scalars(select(OpportunityModel)))) == 17


async def test_vysshaya_proba_admits_without_exams_to_named_hse_programs(db_session: AsyncSession) -> None:
    await seeded(db_session)
    [olympiad] = await catalog.search_opportunities(
        db_session, catalog.OpportunityFilter(text="высшая проба»: информатика")
    )
    names = {p.id: p.name for p in await catalog.search_programs(db_session)}

    linked = {
        names[o.program_id]: (o.condition, o.confirm_min_score, o.subject)
        for o in olympiad.outcomes
        if o.type == "admission_without_exams" and o.program_id is not None
    }

    assert linked == {
        "Прикладная математика и информатика": ("winner", 90, "informatics"),
        "Программная инженерия": ("prize_winner", 85, "informatics"),
        "Компьютерные науки и анализ данных": ("prize_winner", 75, "informatics"),
        "Информационная безопасность": ("prize_winner", 75, "informatics"),
    }


def set_before_the_benefit_links() -> dict[str, Any]:
    """The data set as it was first shipped: the olympiad benefits name no program."""
    data = copy.deepcopy(load_seed_file("fixtures.json"))
    for entry in data["opportunities"]:
        if "Высшая проба" in entry["title"]:
            entry["verified_on"] = "2026-12-10"
            entry["outcomes"] = [
                {**o, "program": None, "subject": None, "confirm_min_score": None, "condition": "prize_winner"}
                for o in entry["outcomes"]
                if o["program"] is None or o["program"]["name"] == "Программная инженерия"
            ]
    return data


async def linked_programs(session: AsyncSession) -> set[str]:
    [olympiad] = await catalog.search_opportunities(
        session, catalog.OpportunityFilter(text="высшая проба»: информатика")
    )
    names = {p.id: p.name for p in await catalog.search_programs(session)}
    return {names[o.program_id] for o in olympiad.outcomes if o.program_id is not None}


async def test_seed_over_an_older_set_brings_its_records_up_to_date(
    db_session: AsyncSession, neighbours: Neighbours
) -> None:
    await seed_sources(db_session, load_seed_file("sources.json"))
    await seed_fixtures(db_session, set_before_the_benefit_links())
    await db_session.commit()
    assert await linked_programs(db_session) == set()

    again = await seed_catalog(db_session)
    await db_session.commit()

    # Only the two olympiads differ from the older set; each gets a new version by the usual rules.
    assert again == {"organizations": 0, "sources": 0, "programs": 0, "opportunities": 0, "updated": 2}
    assert await linked_programs(db_session) == {
        "Прикладная математика и информатика",
        "Программная инженерия",
        "Компьютерные науки и анализ данных",
        "Информационная безопасность",
    }
    [olympiad] = await catalog.search_opportunities(
        db_session, catalog.OpportunityFilter(text="высшая проба»: информатика")
    )
    assert olympiad.verified_at is not None
    assert olympiad.verified_at.date() == date(2026, 12, 11)
    versions = list(
        await db_session.scalars(
            select(OpportunityVersionModel)
            .where(OpportunityVersionModel.opportunity_id == olympiad.id)
            .order_by(OpportunityVersionModel.version)
        )
    )
    assert [(v.version, v.status) for v in versions] == [(1, "auto_published"), (2, "auto_published")]
    assert versions[1].diff is not None
    assert set(versions[1].diff) == {"outcomes"}
    # Plans that hold the olympiad are told that its rules changed, and for which programs.
    assert sorted((e["type"], e["origin"]) for e in neighbours.events) == [("rule_changed", "staff")] * 2
    event = next(e for e in neighbours.events if e["opportunity_id"] == olympiad.id)
    assert len(event["payload"]["program_ids"]) == 4

    third = await seed_catalog(db_session)
    await db_session.commit()
    assert third["updated"] == 0
    assert len(neighbours.events) == 2
    assert len(list(await db_session.scalars(select(OpportunityVersionModel)))) == 17 + 2


async def test_seed_leaves_a_record_the_crawler_has_changed_since(db_session: AsyncSession) -> None:
    await seed_sources(db_session, load_seed_file("sources.json"))
    await seed_fixtures(db_session, set_before_the_benefit_links())
    # The crawler published its own reading of both olympiads after the first seed.
    for version in await db_session.scalars(select(OpportunityVersionModel)):
        if "Высшая проба" in version.snapshot["title"]:
            version.checks = {"passed": True}
    await db_session.commit()

    again = await seed_catalog(db_session)
    await db_session.commit()

    assert again["updated"] == 0
    assert await linked_programs(db_session) == set()


async def test_seed_does_not_overwrite_what_changed_since(db_session: AsyncSession) -> None:
    await seeded(db_session)
    await db_session.execute(update(ProgramModel).values(tuition_price=1))
    await db_session.commit()

    await seeded(db_session)

    assert {p.tuition_price for p in await catalog.search_programs(db_session)} == {1}


async def test_seeded_records_are_published_with_a_source_and_a_verification_date(db_session: AsyncSession) -> None:
    await seeded(db_session)

    found = await catalog.search_opportunities(db_session, catalog.OpportunityFilter())
    assert len(found) == 17
    for opportunity in found:
        assert opportunity.status == "published"
        assert opportunity.url is not None
        assert opportunity.url.startswith("https://")
        assert opportunity.verified_at is not None
        assert opportunity.verified_at.date() in (date(2026, 12, 10), date(2026, 12, 11))  # two rounds of checking
        assert not opportunity.is_stale
    versions = list(await db_session.scalars(select(OpportunityVersionModel)))
    assert {(v.version, v.status) for v in versions} == {(1, "auto_published")}
    assert all(v.source_excerpt and v.checks["manual"]["verified_on"] in ("2026-12-10", "2026-12-11") for v in versions)


def test_seed_files_are_consistent() -> None:
    sources, fixtures = load_seed_file("sources.json"), load_seed_file("fixtures.json")
    organizations = {o["name"] for o in sources["organizations"]}
    urls = [s["url"] for s in sources["sources"]]
    assert len(urls) == len(set(urls))
    assert {s["organization"] for s in sources["sources"]} <= organizations
    assert {s["kind"] for s in sources["sources"]} == {"programs", "olympiad", "course", "internship", "benefits"}
    assert all(s["check"]["robots"] in {"allowed", "unverified"} for s in sources["sources"])
    for opportunity in fixtures["opportunities"]:
        assert opportunity["source_url"] in urls
        assert opportunity["excerpt"]
        for row in (*opportunity["requirements"], *opportunity["outcomes"]):
            assert row["skill_code"] is None or row["skill_code"] in catalog.SKILL_VOCABULARY
    for program in fixtures["programs"]:
        assert set(program["sources"]) <= set(urls)
        assert {e["subject"] for e in program["exam_requirements"]} <= set(catalog.Subject)


# Programs --------------------------------------------------------------------------------------


async def test_program_with_passing_scores_and_exams(db_session: AsyncSession) -> None:
    await seeded(db_session)
    program = await program_named(db_session, "Программная инженерия")

    assert (program.organization_name, program.code, program.level, program.max_total_score) == (
        "НИУ ВШЭ",
        "09.03.04",
        "bachelor",
        300,
    )
    assert await catalog.get_programs(db_session, [program.id, uuid.uuid4()]) == [program]
    assert await catalog.get_admission_stats(db_session, program.id) == [
        catalog.AdmissionStat(year=2026, funding=catalog.Funding.BUDGET, passing_score=297, places=None),
        catalog.AdmissionStat(year=2026, funding=catalog.Funding.PAID, passing_score=221, places=None),
    ]
    exams = await catalog.get_exam_requirements(db_session, program.id)
    assert [(e.year, e.subject, e.exam_kind, e.min_score, e.choice_group) for e in exams] == [
        (2026, "informatics", "ege", 70, None),
        (2026, "math", "ege", 70, None),
        (2026, "russian", "ege", 60, None),
    ]


async def test_subjects_to_choose_from_share_a_group_and_missing_passing_score_is_empty(
    db_session: AsyncSession,
) -> None:
    await seeded(db_session)
    program = await program_named(db_session, "Компьютерные науки и анализ данных")

    exams = await catalog.get_exam_requirements(db_session, program.id)
    assert [(e.subject, e.choice_group) for e in exams] == [
        ("math", None),
        ("russian", None),
        ("informatics", 1),
        ("physics", 1),
    ]
    budget = next(s for s in await catalog.get_admission_stats(db_session, program.id) if s.funding == "budget")
    assert budget.passing_score is None
    assert await catalog.get_admission_stats(db_session, uuid.uuid4()) == []


async def test_program_search_by_text_and_organization(db_session: AsyncSession) -> None:
    await seeded(db_session)
    [itmo] = await catalog.find_organizations(db_session, "итмо")

    assert len(await catalog.search_programs(db_session)) == 6
    assert [p.name for p in await catalog.search_programs(db_session, organization_id=itmo.id)] == [
        "Компьютерные технологии",
        "Разработка программного обеспечения / Software Engineering",
    ]
    assert {p.organization_name for p in await catalog.search_programs(db_session, text="01.03.02")} == {
        "НИУ ВШЭ",
        "Университет ИТМО",
    }
    assert len(await catalog.search_programs(db_session, text="вшэ", limit=2)) == 2
    assert await catalog.search_programs(db_session, text="100%") == []


async def test_inactive_program_is_not_offered_but_can_be_read(db_session: AsyncSession) -> None:
    await seeded(db_session)
    program = await program_named(db_session, "Программная инженерия")
    await db_session.execute(update(ProgramModel).where(ProgramModel.id == program.id).values(is_active=False))
    await db_session.commit()

    assert program.id not in {p.id for p in await catalog.search_programs(db_session)}
    assert [p.is_active for p in await catalog.get_programs(db_session, [program.id])] == [False]


# Organizations ---------------------------------------------------------------------------------


async def test_organization_is_found_by_colloquial_name(db_session: AsyncSession) -> None:
    await seeded(db_session)

    [hse] = await catalog.find_organizations(db_session, "  Вышка ")
    assert (hse.name, hse.kind) == ("НИУ ВШЭ", "university")
    assert "вшэ" in hse.aliases
    assert [o.name for o in await catalog.find_organizations(db_session, "физтех")] == ["МФТИ"]
    # "яндекс" is the exact name of one organization; a part of a name finds every match, so the caller asks.
    assert [o.name for o in await catalog.find_organizations(db_session, "яндекс")] == ["Яндекс"]
    assert [o.name for o in await catalog.find_organizations(db_session, "сириус")] == ["НТУ «Сириус»"]
    assert [o.name for o in await catalog.find_organizations(db_session, "лице")] == ["Яндекс Лицей"]
    assert [o.name for o in await catalog.find_organizations(db_session, "образован")] == ["Т-Образование"]
    assert await catalog.find_organizations(db_session, "бауманка") == []
    assert await catalog.find_organizations(db_session, " ") == []


# Opportunities ---------------------------------------------------------------------------------


async def titles(session: AsyncSession, **conditions: object) -> list[str]:
    filter_ = catalog.OpportunityFilter(**conditions)  # type: ignore[arg-type]
    return [o.title for o in await catalog.search_opportunities(session, filter_)]


async def test_search_filters(db_session: AsyncSession) -> None:
    await seeded(db_session)
    olympiads = ["Олимпиада «Высшая проба»: информатика", "Олимпиада «Высшая проба»: математика"]
    internships = [
        "Стажировка в Яндексе",
        "Стажировка в Яндексе: аналитика данных",
        "Стажировка в Яндексе: бэкенд-разработка",
        "Стажировка в Яндексе: тестирование",
    ]
    lyceum = [
        "Яндекс Лицей: C++: основы",
        "Яндекс Лицей: Python: основы",
        "Яндекс Лицей: SQL и базы данных",
        "Яндекс Лицей: Алгоритмы и структуры данных",
        "Яндекс Лицей: Анализ данных",
        "Яндекс Лицей: Веб-разработка на Django",
        "Яндекс Лицей: Машинное обучение",
        "Яндекс Лицей: Промышленное программирование на Python",
        "Яндекс Лицей: онлайн-специализации",
        "Яндекс Лицей: очные курсы",
        "Яндекс Лицей: самостоятельные онлайн-курсы",
    ]

    # Nearest deadline first, records without a deadline after them.
    assert await titles(db_session) == [*olympiads, *internships, *lyceum]
    assert await titles(db_session, kinds=[catalog.OpportunityKind.OLYMPIAD]) == olympiads
    assert await titles(db_session, kinds=["course", "internship"]) == [*internships, *lyceum]
    assert await titles(db_session, track="spo") == [*internships, *lyceum]  # olympiads are for school
    assert await titles(db_session, track="school", grade=6) == [*internships, *lyceum]
    assert await titles(db_session, track="school", grade=10, kinds=["olympiad"]) == olympiads
    assert await titles(db_session, format="offline", kinds=["course"]) == [
        "Яндекс Лицей: Промышленное программирование на Python",
        "Яндекс Лицей: очные курсы",
    ]
    assert await titles(db_session, format="any", kinds=["course"]) == lyceum
    assert await titles(db_session, deadline_from=TODAY, kinds=["olympiad"]) == []  # registration is over
    assert await titles(db_session, text="высшая проба") == olympiads
    assert await titles(db_session, text="лицей", max_price=0) == lyceum
    assert await titles(db_session, statuses=["pending"]) == []
    assert len(await catalog.search_opportunities(db_session, catalog.OpportunityFilter(), limit=2)) == 2


async def test_opportunities_by_ids_come_with_requirements_and_outcomes(db_session: AsyncSession) -> None:
    await seeded(db_session)
    internship = next(
        o
        for o in await catalog.search_opportunities(
            db_session, catalog.OpportunityFilter(kinds=[catalog.OpportunityKind.INTERNSHIP])
        )
        if o.title == "Стажировка в Яндексе"
    )
    [olympiad, _] = await catalog.search_opportunities(
        db_session, catalog.OpportunityFilter(kinds=[catalog.OpportunityKind.OLYMPIAD])
    )

    found = await catalog.get_opportunities(db_session, [olympiad.id, uuid.uuid4(), internship.id])

    assert found == [olympiad, internship]
    assert sorted((r.type, r.skill_code, r.min_level) for r in internship.requirements) == [
        ("skill", "algorithms", 2),
        ("skill", "programming", 2),
    ]
    assert (olympiad.grade_min, olympiad.grade_max, olympiad.audience_track) == (7, 11, "school")
    assert sorted((o.type, o.condition, o.subject, o.skill_code, o.level) for o in olympiad.outcomes) == [
        ("admission_without_exams", "prize_winner", "informatics", None, None),
        ("admission_without_exams", "prize_winner", "informatics", None, None),
        ("admission_without_exams", "prize_winner", "informatics", None, None),
        ("admission_without_exams", "winner", "informatics", None, None),
        ("exam_100", "prize_winner", "informatics", None, None),
        ("skill", "participation", None, "olymp_informatics", 2),
    ]
    assert await catalog.get_opportunities(db_session, []) == []


async def test_feed_shows_what_fits_the_person_and_is_still_open(db_session: AsyncSession) -> None:
    await seeded(db_session)

    feed = await catalog.get_feed(db_session, track="school", grade=10, free_only=True, today=TODAY)
    # Registration for the olympiads is over; the internships have no known price, so they are not hidden.
    assert len(feed) == 15
    assert {o.kind for o in feed} == {"course", "internship"}
    assert [o.kind for o in feed][:4] == ["course", "internship", "course", "internship"]  # kinds take turns
    before_registration_closed = await catalog.get_feed(db_session, track="school", grade=10, today=date(2026, 9, 1))
    assert [o.kind for o in before_registration_closed][:3] == ["course", "internship", "olympiad"]

    online = await catalog.get_feed(db_session, format="online", exclude_ids=[feed[0].id], today=TODAY, limit=2)
    assert [o.title for o in online] == ["Яндекс Лицей: Python: основы", "Стажировка в Яндексе"]


# HTTP ------------------------------------------------------------------------------------------


async def test_catalog_is_readable_without_signing_in(client: Client, db_session: AsyncSession) -> None:
    await seeded(db_session)

    programs = (await client.get("/api/catalog/programs", params={"text": "программная инженерия"})).json()
    assert [p["name"] for p in programs] == ["Программная инженерия"]

    details = (await client.get(f"/api/catalog/programs/{programs[0]['id']}")).json()
    assert details["program"]["organization_name"] == "НИУ ВШЭ"
    assert {"year": 2026, "funding": "budget", "passing_score": 297, "places": None} in details["admission_stats"]
    assert len(details["exam_requirements"]) == 3

    olympiads = await client.get("/api/catalog/opportunities", params={"kind": "olympiad", "grade": 10})
    assert olympiads.status_code == 200
    assert len(olympiads.json()) == 2
    one = await client.get(f"/api/catalog/opportunities/{olympiads.json()[0]['id']}")
    assert one.json()["deadline_on"] == "2026-09-22"
    assert len(one.json()["outcomes"]) == 6

    organizations = (await client.get("/api/catalog/organizations", params={"name": "вышка"})).json()
    assert [o["name"] for o in organizations] == ["НИУ ВШЭ"]


async def test_unknown_ids_and_bad_parameters(client: Client) -> None:
    missing = await client.get(f"/api/catalog/programs/{uuid.uuid4()}")
    assert (missing.status_code, missing.json()["code"]) == (404, "program_not_found")
    missing = await client.get(f"/api/catalog/opportunities/{uuid.uuid4()}")
    assert (missing.status_code, missing.json()["code"]) == (404, "opportunity_not_found")
    assert (await client.get("/api/catalog/opportunities", params={"kind": "party"})).status_code == 400
    assert (await client.get("/api/catalog/opportunities", params={"limit": 0})).status_code == 400


async def test_feed_endpoint_uses_the_profile_and_hides_what_was_reacted_to(
    client: Client, db_session: AsyncSession, neighbours: Neighbours
) -> None:
    await seeded(db_session)
    assert (await client.get("/api/catalog/feed")).status_code == 401
    registered = await client.post(
        "/api/accounts/register",
        json={
            "email": "masha@example.com",
            "password": "correct horse battery",
            "age_confirmed": True,
            "consent": True,
        },
    )

    everything = (await client.get("/api/catalog/feed")).json()  # onboarding is not passed yet
    assert len(everything) == 15

    neighbours.answers = profile.Profile(
        user_id=uuid.UUID(registered.json()["id"]),
        track=profile.Track.SPO,
        grade=2,
        region="Москва",
        hours_per_week=6,
        paid_prep=False,
        paid_tuition=False,
        prep_budget_monthly=None,
        format=profile.StudyFormat.ONLINE,
    )
    neighbours.reactions = {uuid.UUID(everything[0]["id"]): "like"}

    feed = (await client.get("/api/catalog/feed", params={"limit": 5})).json()
    # Five cards as asked: online courses and internships, without the one the person already reacted to.
    assert len(feed) == 5
    assert everything[0]["id"] not in {o["id"] for o in feed}
    assert all(o["format"] in ("online", None) for o in feed)
    assert {o["kind"] for o in feed} == {"course", "internship"}


async def test_sources_are_registered_for_their_organizations(db_session: AsyncSession) -> None:
    await seeded(db_session)
    rows = await db_session.execute(
        select(OrganizationModel.name, SourceModel.kind, SourceModel.url)
        .join(SourceModel, SourceModel.organization_id == OrganizationModel.id)
        .where(SourceModel.kind == "internship")
        .order_by(OrganizationModel.name)
    )
    assert [(name, url) for name, _, url in rows] == [
        ("VK", "https://internship.vk.company/"),
        ("Сбер", "https://sbergraduate.ru/"),
        ("Т-Банк", "https://education.tbank.ru/start/"),
        ("Яндекс", "https://yandex.ru/yaintern"),
    ]
