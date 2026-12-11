"""Import MSU, SPbU, and Russian IT internship snapshots (or live pages) into the T-Navigator catalog.

Run from ``backend/``:
    python -m tnavigator.modules.catalog.infrastructure.parsers.sync_cli
"""

from __future__ import annotations

import argparse
import asyncio
import json
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from tnavigator.db import get_engine, session_scope
from tnavigator.modules.catalog.application import publishing
from tnavigator.modules.catalog.domain import snapshot as snapshots
from tnavigator.modules.catalog.domain.extraction import title_key
from tnavigator.modules.catalog.domain.values import (
    OpportunityKind,
    OpportunityStatus,
    OrganizationKind,
    ProgramLevel,
    SourceKind,
    Subject,
    VersionStatus,
)
from tnavigator.modules.catalog.infrastructure import repository
from tnavigator.modules.catalog.infrastructure.models import (
    OpportunityModel,
    OpportunityVersionModel,
    OrganizationModel,
    ProgramAdmissionStatModel,
    ProgramExamRequirementModel,
    ProgramModel,
    SourceModel,
)

DATA_DIR = Path(__file__).resolve().parent / "data"
CAMPAIGN_YEAR = 2026
EXAMS_FOR_400_SCALE = 4
MIN_PASSING_SCORE = 100
MAX_PASSING_SCORE = 410

_SUBJECT_MAP: dict[str, Subject] = {
    "математик": Subject.MATH,
    "информатик": Subject.INFORMATICS,
    "русск": Subject.RUSSIAN,
    "физик": Subject.PHYSICS,
    "иностранн": Subject.ENGLISH,
    "английск": Subject.ENGLISH,
    "обществознан": Subject.SOCIAL,
    "хими": Subject.CHEMISTRY,
    "биолог": Subject.BIOLOGY,
    "истори": Subject.HISTORY,
    "географ": Subject.GEOGRAPHY,
    "литератур": Subject.LITERATURE,
}

_ORGANIZATIONS: tuple[dict[str, Any], ...] = (
    {
        "name": "МГУ имени М.В. Ломоносова",
        "kind": OrganizationKind.UNIVERSITY,
        "site_url": "https://cpk.msu.ru/",
        "aliases": ["мгу", "msu", "московский государственный университет"],
        "sources": [("https://cpk.msu.ru/", SourceKind.PROGRAMS)],
    },
    {
        "name": "СПбГУ",
        "kind": OrganizationKind.UNIVERSITY,
        "site_url": "https://abiturient.spbu.ru/",
        "aliases": ["спбгу", "spbu", "санкт-петербургский государственный университет"],
        "sources": [("https://abiturient.spbu.ru/", SourceKind.PROGRAMS)],
    },
    {
        "name": "VK",
        "kind": OrganizationKind.EMPLOYER,
        "site_url": "https://internship.vk.company/",
        "aliases": ["вк", "вконтакте", "vk"],
        "sources": [("https://internship.vk.company/internship", SourceKind.OPPORTUNITIES)],
    },
    {
        "name": "Ozon Tech",
        "kind": OrganizationKind.EMPLOYER,
        "site_url": "https://job.ozon.ru/internship/",
        "aliases": ["озон", "ozon", "ozon tech"],
        "sources": [("https://job.ozon.ru/internship/", SourceKind.OPPORTUNITIES)],
    },
    {
        "name": "Т-Банк",
        "kind": OrganizationKind.EMPLOYER,
        "site_url": "https://education.tbank.ru/start/",
        "aliases": ["тбанк", "тинькофф", "t-bank", "т-старт"],
        "sources": [("https://education.tbank.ru/start/", SourceKind.OPPORTUNITIES)],
    },
)

_INTERNSHIP_RECORDS: tuple[dict[str, Any], ...] = (
    {
        "organization": "Т-Банк",
        "source_url": "https://education.tbank.ru/start/",
        "kind": OpportunityKind.INTERNSHIP,
        "title": "Стажировка Т-Старт",
        "url": "https://education.tbank.ru/start/",
        "audience_track": "any",
        "format": "any",
        "grade_min": None,
        "grade_max": None,
        "price": 0,
        "hours_total": None,
        "hours_per_week": 20,
        "starts_on": None,
        "deadline_on": None,
        "ends_on": None,
        "requirements": [],
        "outcomes": [],
        "excerpt": [
            "График от 20 до 40 часов в неделю можно согласовать с командой.",
            "Доступны удалённый формат и работа в офисе. Стажировка оплачивается.",
            "Направления: аналитик, ИТ-аналитик, бэкенд, фронтенд, ML и мобильная разработка.",
        ],
        "note": "Снимок условий Т-Старт (t-bank-hakaton)",
    },
    {
        "organization": "VK",
        "source_url": "https://internship.vk.company/internship",
        "kind": OpportunityKind.INTERNSHIP,
        "title": "Стажировка VK",
        "url": "https://internship.vk.company/internship",
        "audience_track": "any",
        "format": "any",
        "grade_min": None,
        "grade_max": None,
        "price": 0,
        "hours_total": None,
        "hours_per_week": 20,
        "starts_on": None,
        "deadline_on": None,
        "ends_on": None,
        "requirements": [],
        "outcomes": [],
        "excerpt": [
            "Программы на 3 или 6 месяцев, в учебное время от 20 часов в неделю.",
            "Офисный, гибридный или удалённый формат зависит от позиции.",
            "Этапы отбора: тест, профильное задание и технические собеседования.",
        ],
        "note": "Снимок условий стажировки VK (t-bank-hakaton)",
    },
    {
        "organization": "Ozon Tech",
        "source_url": "https://job.ozon.ru/internship/",
        "kind": OpportunityKind.INTERNSHIP,
        "title": "Стажировка в Ozon Tech",
        "url": "https://job.ozon.ru/internship/",
        "audience_track": "any",
        "format": "any",
        "grade_min": None,
        "grade_max": None,
        "price": 0,
        "hours_total": None,
        "hours_per_week": 30,
        "starts_on": None,
        "deadline_on": None,
        "ends_on": None,
        "requirements": [],
        "outcomes": [],
        "excerpt": [
            "Ozon Tech приглашает студентов технических специальностей (гибрид или удалённо).",
            "Срочный договор на 6 месяцев, стажировка оплачивается.",
            "После успешного технического интервью приглашают в команду.",
        ],
        "note": "Снимок условий Ozon Tech (t-bank-hakaton)",
    },
)


def _map_subject(raw: str) -> Subject | None:
    low = raw.casefold()
    for prefix, subject in _SUBJECT_MAP.items():
        if prefix in low:
            return subject
    return None


def _parse_int(value: Any) -> int | None:
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        digits = re.sub(r"\D", "", value)
        return int(digits) if digits else None
    return None


def _program_level(code: str, level_raw: str | None) -> ProgramLevel:
    low = (level_raw or "").casefold()
    if "специал" in low or ".05." in code:
        return ProgramLevel.SPECIALIST
    return ProgramLevel.BACHELOR


async def _ensure_org_and_sources(session: AsyncSession) -> dict[str, OrganizationModel]:
    orgs: dict[str, OrganizationModel] = {}
    for entry in _ORGANIZATIONS:
        org = await repository.get_organization_by_name(session, entry["name"])
        if org is None:
            org = OrganizationModel(
                name=entry["name"],
                kind=entry["kind"],
                site_url=entry["site_url"],
                aliases=entry["aliases"],
            )
            session.add(org)
            await session.flush()
        orgs[entry["name"]] = org
        for src_url, src_kind in entry["sources"]:
            existing_src = await session.scalar(select(SourceModel.id).where(SourceModel.url == src_url))
            if existing_src is None:
                session.add(
                    SourceModel(
                        organization_id=org.id,
                        url=src_url,
                        kind=src_kind,
                        crawl_interval_hours=24,
                    )
                )
    await session.flush()
    return orgs


async def _upsert_program(
    session: AsyncSession,
    org: OrganizationModel,
    *,
    name: str,
    code: str,
    level: ProgramLevel,
    budget_places: int | None,
    paid_places: int | None,
    passing_score: int | None,
    exams: list[str],
) -> bool:
    clean_name = " ".join(name.split()).strip()[:200]
    if not clean_name or await repository.find_program(session, org.id, clean_name) is not None:
        return False

    program = ProgramModel(
        organization_id=org.id,
        name=clean_name,
        code=code[:20] if code else None,
        level=level,
        tuition_price=None,
        max_total_score=400 if len(exams) >= EXAMS_FOR_400_SCALE else 300,
    )
    session.add(program)
    await session.flush()

    if budget_places is not None or passing_score is not None:
        session.add(
            ProgramAdmissionStatModel(
                program_id=program.id,
                year=CAMPAIGN_YEAR,
                funding="budget",
                passing_score=passing_score,
                places=budget_places,
            )
        )
    if paid_places is not None and paid_places > 0:
        session.add(
            ProgramAdmissionStatModel(
                program_id=program.id,
                year=CAMPAIGN_YEAR,
                funding="paid",
                passing_score=None,
                places=paid_places,
            )
        )

    seen_subjects: set[Subject] = set()
    for raw_exam in exams:
        subj = _map_subject(raw_exam)
        if subj is not None and subj not in seen_subjects:
            seen_subjects.add(subj)
            session.add(
                ProgramExamRequirementModel(
                    program_id=program.id,
                    year=CAMPAIGN_YEAR,
                    subject=subj,
                    exam_kind="ege",
                    min_score=None,
                    choice_group=None,
                )
            )
    return True


async def _sync_msu(session: AsyncSession, msu_org: OrganizationModel) -> int:
    added = 0
    msu_file = DATA_DIR / "msu" / "programs_bachelor.json"
    scores_file = DATA_DIR / "msu" / "passing_scores.json"
    score_by_name: dict[str, int] = {}
    if scores_file.is_file():
        scores_raw = json.loads(scores_file.read_text(encoding="utf-8"))
        if isinstance(scores_raw, list):
            for row in scores_raw:
                if isinstance(row, dict) and row.get("program_name"):
                    val = _parse_int(row.get("passing_score"))
                    if val and MIN_PASSING_SCORE <= val <= MAX_PASSING_SCORE:
                        score_by_name[str(row["program_name"]).casefold()] = val

    if not msu_file.is_file():
        return 0
    msu_items = json.loads(msu_file.read_text(encoding="utf-8"))
    for item in msu_items:
        if not isinstance(item, dict):
            continue
        code = str(item.get("code") or "")
        faculty = str(item.get("faculty") or "").strip()
        desc = str(item.get("description") or "").strip()
        base_name = str(item.get("program_name") or item.get("name") or desc or code).strip()
        if faculty and faculty.casefold() not in base_name.casefold():
            full_name = f"{base_name} ({faculty})"
        else:
            full_name = base_name
        exams = [str(e) for e in (item.get("exams") or [])]
        ps = score_by_name.get(base_name.casefold())
        if await _upsert_program(
            session,
            msu_org,
            name=full_name,
            code=code,
            level=_program_level(code, str(item.get("level") or "")),
            budget_places=_parse_int(item.get("budget_seats")),
            paid_places=_parse_int(item.get("paid_seats")),
            passing_score=ps,
            exams=exams,
        ):
            added += 1
    return added


async def _sync_spbu(session: AsyncSession, spbu_org: OrganizationModel) -> int:
    spbu_file = DATA_DIR / "spbu" / "programs_bachelor.json"
    if not spbu_file.is_file():
        return 0
    added = 0
    spbu_items = json.loads(spbu_file.read_text(encoding="utf-8"))
    for item in spbu_items:
        if not isinstance(item, dict):
            continue
        code = str(item.get("code") or "")
        name = str(item.get("program_name") or item.get("direction") or code).strip()
        exams = [str(e) for e in (item.get("exams") or [])]
        if await _upsert_program(
            session,
            spbu_org,
            name=name,
            code=code,
            level=_program_level(code, None),
            budget_places=_parse_int(item.get("budget_seats")),
            paid_places=_parse_int(item.get("paid_seats")),
            passing_score=None,
            exams=exams,
        ):
            added += 1
    return added


async def sync_msu_and_spbu(session: AsyncSession, orgs: dict[str, OrganizationModel]) -> dict[str, int]:
    added_programs = await _sync_msu(session, orgs["МГУ имени М.В. Ломоносова"])
    added_programs += await _sync_spbu(session, orgs["СПбГУ"])
    await session.flush()
    return {"programs": added_programs}


async def sync_internships(session: AsyncSession, orgs: dict[str, OrganizationModel]) -> dict[str, int]:
    added_opps = 0
    verified_at = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)
    for entry in _INTERNSHIP_RECORDS:
        org = orgs[entry["organization"]]
        siblings = await repository.opportunities_of_organization(session, org.id)
        if any(title_key(o.title) == title_key(entry["title"]) for o in siblings):
            continue
        source_id = await session.scalar(select(SourceModel.id).where(SourceModel.url == entry["source_url"]))
        opportunity = OpportunityModel(
            organization_id=org.id,
            source_id=source_id,
            kind=entry["kind"],
            title=entry["title"],
            url=entry["url"],
            status=OpportunityStatus.PENDING,
        )
        session.add(opportunity)
        await session.flush()
        snapshot = snapshots.canonical({**entry, "outcomes": []})
        version = OpportunityVersionModel(
            opportunity_id=opportunity.id,
            version=1,
            snapshot=snapshot,
            diff=None,
            source_excerpt="\n".join(entry["excerpt"]),
            checks={"passed": True, "manual": {"verified_on": "2026-12-10", "note": entry["note"]}},
            status=VersionStatus.AUTO_PUBLISHED,
        )
        session.add(version)
        await session.flush()
        await publishing.apply_snapshot(session, opportunity, snapshot)
        opportunity.status = OpportunityStatus.PUBLISHED
        opportunity.verified_at = verified_at
        opportunity.current_version = 1
        added_opps += 1
    await session.flush()
    return {"opportunities": added_opps}


async def sync_all(session: AsyncSession) -> dict[str, int]:
    """Idempotently import MSU, SPbU, and internship snapshots into the catalog."""
    orgs = await _ensure_org_and_sources(session)
    prog_counts = await sync_msu_and_spbu(session, orgs)
    opp_counts = await sync_internships(session, orgs)
    return {**prog_counts, **opp_counts}


async def _run_cli() -> None:
    async with session_scope() as session:
        added = await sync_all(session)
    await get_engine().dispose()
    print("Synced parsers:", ", ".join(f"{k}={v}" for k, v in added.items()))  # noqa: T201


def main() -> None:
    parser = argparse.ArgumentParser(description="Импорт программ МГУ, СПбГУ и стажировок в каталог Т-Навигатора.")
    parser.parse_args()
    asyncio.run(_run_cli())


if __name__ == "__main__":
    main()
