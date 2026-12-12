"""The synthetic demo set: loaded and taken away as a whole, never passing for verified data."""

from datetime import date

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from tnavigator.modules.catalog import interface as catalog
from tnavigator.modules.catalog.application.demo import DEMO_FILE, load_demo, remove_demo
from tnavigator.modules.catalog.application.seed import SYNTHETIC, load_seed_file
from tnavigator.modules.catalog.domain.extraction import title_key
from tnavigator.modules.catalog.infrastructure.models import OpportunityModel, OpportunityVersionModel

DEMO = load_seed_file(DEMO_FILE)
VERIFIED = load_seed_file("fixtures.json")
TODAY = date(2026, 12, 11)
# Regions of the onboarding list, and one more real region named by the set.
REAL_REGIONS = {
    "Москва",
    "Санкт-Петербург",
    "Московская область",
    "Республика Татарстан",
    "Новосибирская область",
    "Свердловская область",
    "Краснодарский край",
    "Нижегородская область",
    "Ленинградская область",
}


async def filled(session: AsyncSession) -> dict[str, int]:
    await catalog.load_fixture_catalog(session)
    counts = await load_demo(session)
    await session.commit()
    return counts


async def everything(session: AsyncSession) -> list[catalog.Opportunity]:
    return await catalog.search_opportunities(session, catalog.OpportunityFilter(), limit=500)


def test_the_set_shares_no_record_with_the_verified_set() -> None:
    verified = {(e["organization"], title_key(e["title"])) for e in VERIFIED["opportunities"]}
    demo = {(e["organization"], title_key(e["title"])) for e in DEMO["opportunities"]}
    assert len(demo) == len(DEMO["opportunities"])
    assert verified.isdisjoint(demo)
    verified_programs = {(p["organization"], p["name"]) for p in VERIFIED["programs"]}
    assert verified_programs.isdisjoint({(p["organization"], p["name"]) for p in DEMO["programs"]})


def test_the_set_names_only_real_regions_and_ties_benefits_to_programs_that_exist() -> None:
    regions = {
        region
        for entry in DEMO["opportunities"]
        for requirement in entry["requirements"]
        if requirement["type"] == "region"
        for region in requirement["value"]["regions"]
    }
    assert regions <= REAL_REGIONS
    # Benefits may point at the verified programs too (decision 95): they go away with the demo set.
    known = {(p["organization"], p["name"]) for p in [*DEMO["programs"], *VERIFIED["programs"]]}
    named = {
        (o["program"]["organization"], o["program"]["name"])
        for entry in DEMO["opportunities"]
        for o in entry["outcomes"]
        if o["program"]
    }
    assert named <= known
    assert all(not e["url"] and not e["source_url"] for e in DEMO["opportunities"])


async def test_loaded_records_are_never_shown_as_verified(db_session: AsyncSession) -> None:
    counts = await filled(db_session)

    assert counts == {
        "organizations": 12,  # the demo organizations that the verified set does not have
        "restored": 0,
        "programs": len(DEMO["programs"]),
        "opportunities": len(DEMO["opportunities"]),
        "updated": 0,
    }
    found = await everything(db_session)
    demo_titles = {e["title"] for e in DEMO["opportunities"]}
    demo, verified = [o for o in found if o.title in demo_titles], [o for o in found if o.title not in demo_titles]
    assert len(demo) == len(DEMO["opportunities"])
    assert all(o.verified_at is None and o.url is None for o in demo)
    assert len(verified) == len(VERIFIED["opportunities"])
    assert all(o.verified_at is not None for o in verified)
    versions = list(await db_session.scalars(select(OpportunityVersionModel)))
    assert sum(SYNTHETIC in (v.checks or {}) for v in versions) == len(DEMO["opportunities"])


async def test_links_between_stages_and_to_programs_are_found_on_the_first_load(db_session: AsyncSession) -> None:
    await filled(db_session)
    found = {o.title: o for o in await everything(db_session)}
    programs = {p.id: p.organization_name for p in await catalog.search_programs(db_session, limit=500)}

    qualifying = found["Олимпиада «Физтех» по информатике: отборочный этап"]
    [next_stage] = [o for o in qualifying.outcomes if o.type == "next_stage"]
    assert next_stage.next_opportunity_id == found["Олимпиада «Физтех» по информатике: заключительный этап"].id
    test = found["Отборочный тест на стажировку в Т-Банке"]
    assert test.outcomes[0].next_opportunity_id == found["Стажировка разработчиком в Т-Банке"].id
    final = found["Олимпиада «Физтех» по информатике: заключительный этап"]
    universities = {programs[o.program_id] for o in final.outcomes if o.program_id}
    assert len(universities) >= 2  # one diploma, benefits at several universities: a shared node


async def test_repeating_the_load_changes_nothing(db_session: AsyncSession) -> None:
    await filled(db_session)

    again = await load_demo(db_session)

    assert set(again.values()) == {0}


async def test_taking_the_set_away_hides_it_and_keeps_the_verified_records(db_session: AsyncSession) -> None:
    await filled(db_session)

    removed = await remove_demo(db_session)
    await db_session.commit()

    assert removed == {"programs": len(DEMO["programs"]), "opportunities": len(DEMO["opportunities"])}
    assert {o.title for o in await everything(db_session)} == {e["title"] for e in VERIFIED["opportunities"]}
    assert len(await catalog.search_programs(db_session, limit=500)) == len(VERIFIED["programs"])
    archived = await db_session.scalars(select(OpportunityModel).where(OpportunityModel.status == "archived"))
    assert len(list(archived)) == len(DEMO["opportunities"])  # archived, not deleted: plans may refer to them

    restored = await load_demo(db_session)
    await db_session.commit()

    assert restored["restored"] == len(DEMO["programs"]) + len(DEMO["opportunities"])
    assert len(await everything(db_session)) == len(DEMO["opportunities"]) + len(VERIFIED["opportunities"])


async def test_feed_leaves_out_offers_tied_to_other_regions(db_session: AsyncSession) -> None:
    await filled(db_session)

    kazan = await catalog.get_feed(db_session, region="Республика Татарстан", today=TODAY, limit=200)
    moscow = await catalog.get_feed(db_session, region="москва", today=TODAY, limit=200)

    assert "Информатика ЕГЭ: очные занятия, Казань" in {o.title for o in kazan}
    assert "Информатика ЕГЭ: очные занятия, Казань" not in {o.title for o in moscow}
    assert "Математика ЕГЭ: очные занятия, Москва" in {o.title for o in moscow}  # case does not matter
    assert "Математика ЕГЭ: очные занятия, Москва" not in {o.title for o in kazan}
    anywhere = {o.title for o in await catalog.get_feed(db_session, today=TODAY, limit=200)}
    assert {o.title for o in kazan} | {o.title for o in moscow} <= anywhere


async def test_verified_programs_get_olympiad_benefits_only_while_the_set_is_loaded(db_session: AsyncSession) -> None:
    await filled(db_session)
    hse = next(p for p in await catalog.search_programs(db_session, limit=500) if p.organization_name == "НИУ ВШЭ")

    def benefit_titles(opportunities: list[catalog.Opportunity]) -> set[str]:
        return {o.title for o in opportunities for outcome in o.outcomes if outcome.program_id == hse.id}

    assert "Межвузовская олимпиада по информатике" in benefit_titles(await everything(db_session))

    await remove_demo(db_session)
    await db_session.commit()

    assert benefit_titles(await everything(db_session)) <= {e["title"] for e in VERIFIED["opportunities"]}
