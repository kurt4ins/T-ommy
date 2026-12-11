"""A small hand-built catalog and a couple of people for the planning tests.

Everything is written with the catalog's and the profile's public types, the way the real
modules will hand it over, and converted with the planning module's own mapping.
"""

import uuid
from datetime import date
from typing import Any

from tnavigator.modules.catalog import interface as catalog
from tnavigator.modules.planning.application.facts import opportunity_facts, person_facts, program_facts
from tnavigator.modules.planning.domain.builder import VariantTarget
from tnavigator.modules.planning.domain.facts import OpportunityFacts, Person, ProgramFacts
from tnavigator.modules.profile import interface as profile

TODAY = date(2026, 12, 14)  # a Monday
ADMISSION_YEAR = 2028


def uid(name: str) -> uuid.UUID:
    """A stable id for a readable name, so that failures are easy to read."""
    return uuid.uuid5(uuid.NAMESPACE_DNS, f"tnav-test.{name}")


ITMO, HSE, MIPT, CU, TBANK, SIRIUS = (uid(n) for n in ("itmo", "hse", "mipt", "cu", "tbank", "sirius"))


def program(name: str, organization_id: uuid.UUID, *, scale: int = 300) -> catalog.Program:
    return catalog.Program(
        id=uid(name),
        organization_id=organization_id,
        organization_name=name.split("_", maxsplit=1)[0].upper(),
        name=name,
        code="09.03.04",
        level="bachelor",
        tuition_price=400_000,
        max_total_score=scale,
        is_active=True,
    )


def rule(
    subject: str, minimum: int | None = 40, *, group: int | None = None, kind: str = "ege", year: int = 2026
) -> catalog.ExamRequirement:
    return catalog.ExamRequirement(year, subject, catalog.ExamKind(kind), minimum, group)


def stat(funding: str, passing: int | None, *, year: int = 2026) -> catalog.AdmissionStat:
    return catalog.AdmissionStat(year, catalog.Funding(funding), passing, 100)


def outcome(
    name: str,
    type_: str,
    *,
    condition: str | None = None,
    confirm: int | None = None,
    skill: str | None = None,
    level: int | None = None,
    program_name: str | None = None,
    subject: str | None = None,
    points: int | None = None,
    next_: str | None = None,
) -> catalog.Outcome:
    return catalog.Outcome(
        id=uid(f"outcome.{name}"),
        type=catalog.OutcomeType(type_),
        condition=catalog.OutcomeCondition(condition) if condition else None,
        confirm_min_score=confirm,
        skill_code=skill,
        level=level,
        program_id=uid(program_name) if program_name else None,
        subject=subject,
        points=points,
        next_opportunity_id=uid(next_) if next_ else None,
    )


def requirement(
    type_: str, *, skill: str | None = None, level: int | None = None, value: dict[str, Any] | None = None
) -> catalog.Requirement:
    return catalog.Requirement(catalog.RequirementType(type_), skill, level, value)


def opportunity(
    name: str,
    kind: str,
    *,
    organization_id: uuid.UUID = SIRIUS,
    hours: int | None = 20,
    per_week: int | None = None,
    starts: date | None = None,
    deadline: date | None = None,
    ends: date | None = None,
    price: int | None = 0,
    track: str | None = None,
    grades: tuple[int | None, int | None] = (None, None),
    status: str = "published",
    stale: bool = False,
    requirements: tuple[catalog.Requirement, ...] = (),
    outcomes: tuple[catalog.Outcome, ...] = (),
) -> catalog.Opportunity:
    return catalog.Opportunity(
        id=uid(name),
        organization_id=organization_id,
        organization_name="org",
        kind=catalog.OpportunityKind(kind),
        title=name,
        url=f"https://example.org/{name}",
        audience_track=track,
        grade_min=grades[0],
        grade_max=grades[1],
        format="online",
        price=price,
        hours_total=hours,
        hours_per_week=per_week,
        starts_on=starts,
        deadline_on=deadline,
        ends_on=ends,
        status=catalog.OpportunityStatus(status),
        is_stale=stale,
        verified_at=None,
        requirements=requirements,
        outcomes=outcomes,
    )


# --- universities -------------------------------------------------------------------------

PROGRAMS: dict[str, tuple[catalog.Program, list[catalog.AdmissionStat], list[catalog.ExamRequirement]]] = {
    # Maths and Russian are mandatory; informatics or physics by choice.
    "itmo_se": (
        program("itmo_se", ITMO),
        [stat("budget", 280), stat("paid", 230), stat("budget", 275, year=2025)],
        [rule("math", 60), rule("russian", 50), rule("informatics", 60, group=1), rule("physics", 55, group=1)],
    ),
    "itmo_ai": (
        program("itmo_ai", ITMO),
        [stat("budget", 290), stat("paid", 240)],
        [rule("math", 65), rule("russian", 50), rule("informatics", 65)],
    ),
    "hse_se": (
        program("hse_se", HSE),
        [stat("budget", 295), stat("paid", 250)],
        [rule("math", 70), rule("russian", 60), rule("informatics", 70)],
    ),
    "mipt_ami": (
        program("mipt_ami", MIPT),
        [stat("budget", 300), stat("paid", 255)],
        [rule("math", 65), rule("russian", 50), rule("informatics", 65, group=1), rule("physics", 65, group=1)],
    ),
    # A 400-point program with the university's own maths test.
    "cu_dvi": (
        program("cu_dvi", CU, scale=400),
        [stat("budget", 370), stat("paid", 310)],
        [rule("math", 60), rule("russian", 50), rule("informatics", 60), rule("math", 45, kind="internal")],
    ),
}

# --- opportunities ------------------------------------------------------------------------

OPPORTUNITIES: list[catalog.Opportunity] = [
    opportunity(
        "course_math",
        "course",
        hours=60,
        deadline=date(2027, 5, 30),
        outcomes=(outcome("course_math.skill", "skill", skill="math", level=2, subject="math"),),
    ),
    opportunity(
        "course_informatics",
        "course",
        hours=48,
        deadline=date(2027, 5, 30),
        outcomes=(outcome("course_informatics.skill", "skill", skill="informatics", level=2),),
    ),
    opportunity(
        "course_russian",
        "course",
        hours=30,
        deadline=date(2027, 5, 30),
        outcomes=(outcome("course_russian.cert", "certificate", subject="russian"),),
    ),
    opportunity(
        "course_informatics_paid",
        "course",
        hours=30,
        price=15_000,
        deadline=date(2027, 5, 30),
        outcomes=(outcome("course_informatics_paid.skill", "skill", skill="informatics", level=3),),
    ),
    # A course with its own dates that gives the skill an olympiad asks for.
    opportunity(
        "course_algorithms",
        "course",
        hours=24,
        per_week=4,
        starts=date(2027, 1, 11),
        ends=date(2027, 2, 19),
        deadline=date(2027, 1, 10),
        outcomes=(outcome("course_algorithms.skill", "skill", skill="algorithms", level=2),),
    ),
    # One olympiad gives a benefit in two programs of two universities: a shared node.
    opportunity(
        "olymp_vp_qualifying",
        "olympiad",
        organization_id=HSE,
        hours=12,
        deadline=date(2027, 1, 20),
        outcomes=(outcome("vp.next", "next_stage", condition="prize_winner", next_="olymp_vp_final"),),
    ),
    opportunity(
        "olymp_vp_final",
        "olympiad",
        organization_id=HSE,
        hours=40,
        deadline=date(2027, 3, 15),
        requirements=(requirement("skill", skill="algorithms", level=2),),
        outcomes=(
            outcome(
                "vp.bvi",
                "admission_without_exams",
                condition="winner",
                confirm=75,
                subject="informatics",
                program_name="hse_se",
            ),
            outcome(
                "vp.100", "exam_100", condition="prize_winner", confirm=75, subject="informatics", program_name="hse_se"
            ),
            outcome("vp.100.itmo", "exam_100", condition="prize_winner", subject="informatics", program_name="itmo_se"),
        ),
    ),
    opportunity(
        "olymp_itmo",
        "olympiad",
        organization_id=ITMO,
        hours=30,
        deadline=date(2027, 2, 28),
        outcomes=(
            outcome("itmo.100", "exam_100", condition="prize_winner", subject="informatics", program_name="itmo_ai"),
        ),
    ),
    opportunity(
        "olymp_past",
        "olympiad",
        hours=10,
        deadline=date(2026, 11, 1),
        outcomes=(outcome("past.points", "extra_points", points=5),),
    ),
    opportunity(
        "volunteer_points",
        "event",
        hours=6,
        deadline=date(2027, 4, 1),
        outcomes=(outcome("volunteer.points", "extra_points", points=4),),
    ),
    # --- the internship track for a college student ---
    opportunity(
        "course_python",
        "course",
        track="spo",
        hours=40,
        deadline=date(2027, 3, 1),
        outcomes=(outcome("course_python.skill", "skill", skill="python", level=2),),
    ),
    opportunity(
        "course_sql",
        "course",
        hours=16,
        deadline=date(2027, 3, 1),
        outcomes=(outcome("course_sql.skill", "skill", skill="sql", level=1),),
    ),
    opportunity(
        "tbank_test",
        "exam",
        organization_id=TBANK,
        track="spo",
        hours=8,
        deadline=date(2027, 4, 1),
        requirements=(requirement("skill", skill="python", level=2),),
        outcomes=(outcome("tbank.next", "next_stage", next_="tbank_internship"),),
    ),
    opportunity(
        "tbank_internship",
        "internship",
        organization_id=TBANK,
        track="spo",
        hours=480,
        deadline=date(2027, 4, 20),
        requirements=(requirement("skill", skill="sql", level=1), requirement("grade", value={"min": 2})),
    ),
    opportunity(
        "yandex_internship",
        "internship",
        organization_id=uid("yandex"),
        track="spo",
        hours=400,
        deadline=date(2027, 5, 10),
        requirements=(requirement("skill", skill="python", level=2),),
    ),
    opportunity(
        "meetup",
        "event",
        organization_id=TBANK,
        hours=3,
        deadline=date(2027, 1, 30),
        outcomes=(outcome("meetup.portfolio", "portfolio"),),
    ),
]


def opportunity_facts_of(name: str, kind: str, **kwargs: Any) -> OpportunityFacts:
    return opportunity_facts(opportunity(name, kind, **kwargs))


def programs(*names: str) -> dict[str, ProgramFacts]:
    return {name: program_facts(*PROGRAMS[name]) for name in names}


def catalog_facts(*extra: catalog.Opportunity) -> tuple[OpportunityFacts, ...]:
    return tuple(opportunity_facts(o) for o in [*OPPORTUNITIES, *extra])


def variants(*names: str, funding: str = "budget") -> tuple[VariantTarget, ...]:
    """Program variants, or opportunity variants for names that are not programs."""
    return tuple(
        VariantTarget(uid(f"variant.{name}"), index, program=program_facts(*PROGRAMS[name]), funding=funding)
        if name in PROGRAMS
        else VariantTarget(uid(f"variant.{name}"), index, opportunity_id=uid(name))
        for index, name in enumerate(names, start=1)
    )


def answers(
    *,
    track: str = "school",
    grade: int = 10,
    hours: int = 10,
    paid_prep: bool = False,
    paid_tuition: bool = False,
    region: str = "Москва",
) -> profile.Profile:
    return profile.Profile(
        user_id=uid("user"),
        track=profile.Track(track),
        grade=grade,
        region=region,
        hours_per_week=hours,
        paid_prep=paid_prep,
        paid_tuition=paid_tuition,
        prep_budget_monthly=None,
        format=profile.StudyFormat.ANY,
    )


def exam_score(subject: str, score: int, kind: str = "trial", taken_on: date | None = None) -> profile.ExamScore:
    return profile.ExamScore(subject, score, profile.ExamScoreKind(kind), taken_on)


def achievement(name: str, result: str) -> profile.Achievement:
    return profile.Achievement(
        id=uid(f"achievement.{name}"),
        title=name,
        result=profile.AchievementResult(result),
        opportunity_id=uid(name),
        step_id=None,
        obtained_on=None,
    )


def person(
    *,
    track: str = "school",
    grade: int = 10,
    hours: int = 10,
    paid_prep: bool = False,
    skills: dict[str, int] | None = None,
    scores: tuple[profile.ExamScore, ...] = (),
    achievements: tuple[profile.Achievement, ...] = (),
) -> Person:
    return person_facts(
        answers(track=track, grade=grade, hours=hours, paid_prep=paid_prep),
        skill_levels=skills or {},
        scores=scores,
        achievements=achievements,
    )
