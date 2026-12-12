"""Admission numbers and "what if" scenarios over HTTP."""

import uuid
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from tests.planning import world
from tests.planning.conftest import Client, Neighbours, accept, by_title, create_university_goal, propose
from tests.planning.world import uid
from tnavigator.modules.planning.infrastructure.models import PlanVersionModel, StepModel


def scores(neighbours: Neighbours, **subjects: int) -> None:
    neighbours.profile.scores = [world.exam_score(subject, score) for subject, score in subjects.items()]


def gaps(variant: dict[str, Any]) -> dict[str, int | None]:
    return {c["funding"]: c["gap"] for c in variant["result"]["comparisons"]}


async def test_admission_shows_total_passing_score_year_and_gap_for_every_program(
    client: Client, schoolgirl: uuid.UUID, neighbours: Neighbours
) -> None:
    await create_university_goal(client, "hse_se", "itmo_se")
    scores(neighbours, math=90, russian=85, informatics=95)

    response = await client.get("/api/planning/admission")

    assert response.status_code == 200
    hse, itmo = response.json()["variants"]
    assert (hse["label"], hse["variant_id"] != itmo["variant_id"]) == ("HSE · hse_se", True)
    assert hse["result"]["total"] == 270
    assert hse["result"]["max_total_score"] == 300
    assert (hse["result"]["rules_year"], hse["result"]["admission_year"], hse["result"]["rules_confirmed"]) == (
        2026,
        2028,
        False,
    )
    assert hse["result"]["comparisons"] == [
        {
            "funding": "budget",
            "verdict": "fails",
            "passing_score": 295,
            "passing_year": 2026,
            "gap": -25,
            "reasons": ["below_passing"],
        }
    ]
    assert gaps(itmo) == {"budget": -10}
    assert [s["basis"] for s in hse["result"]["subjects"]] == ["trial", "trial", "trial"]


async def test_paid_gap_is_shown_next_to_budget_when_the_person_considers_paid_tuition(
    client: Client, schoolgirl: uuid.UUID, neighbours: Neighbours
) -> None:
    neighbours.profile.onboard(schoolgirl, paid_tuition=True)
    await create_university_goal(client, "hse_se")
    scores(neighbours, math=90, russian=85, informatics=95)

    variant = (await client.get("/api/planning/admission")).json()["variants"][0]

    assert gaps(variant) == {"budget": -25, "paid": 20}


async def test_paid_variant_shows_both_gaps_whatever_the_profile_says(
    client: Client, schoolgirl: uuid.UUID, neighbours: Neighbours
) -> None:
    await client.post(
        "/api/planning/goal",
        json={"type": "university", "title": "Цель", "program_ids": [str(uid("hse_se"))], "funding": "paid"},
    )
    scores(neighbours, math=90, russian=85, informatics=95)

    variant = (await client.get("/api/planning/admission")).json()["variants"][0]

    assert variant["funding"] == "paid"
    assert gaps(variant) == {"budget": -25, "paid": 20}


async def test_missing_score_gives_unknown_without_total_or_gap(
    client: Client, schoolgirl: uuid.UUID, neighbours: Neighbours
) -> None:
    await create_university_goal(client, "hse_se")
    scores(neighbours, math=90)

    result = (await client.get("/api/planning/admission")).json()["variants"][0]["result"]

    assert result["total"] is None
    assert result["comparisons"][0]["verdict"] == "unknown"
    assert result["comparisons"][0]["gap"] is None
    assert [(p["reason"], p["subjects"]) for p in result["problems"]] == [
        ("missing_score", ["informatics"]),
        ("missing_score", ["russian"]),
    ]


async def test_olympiad_achievement_replaces_the_subject_score_with_100(
    client: Client, schoolgirl: uuid.UUID, neighbours: Neighbours
) -> None:
    await create_university_goal(client, "itmo_ai")
    scores(neighbours, math=80, russian=80, informatics=70)
    neighbours.profile.achievements = [world.achievement("olymp_itmo", "prize_winner")]

    result = (await client.get("/api/planning/admission")).json()["variants"][0]["result"]

    assert result["total"] == 260
    assert result["benefits"][0]["state"] == "applied"


async def test_olympiad_won_as_a_step_of_the_plan_counts_before_the_profile_knows(
    client: Client, schoolgirl: uuid.UUID, neighbours: Neighbours
) -> None:
    await create_university_goal(client, "itmo_ai")
    scores(neighbours, math=80, russian=80, informatics=70)
    version = await accept(client, (await propose(client, strategies=["olympiads"]))["versions"][0])
    olympiad = by_title(version)["olymp_itmo"]

    await client.post(f"/api/planning/steps/{olympiad['id']}/status", json={"status": "done", "result": "winner"})

    result = (await client.get("/api/planning/admission")).json()["variants"][0]["result"]
    assert result["total"] == 260


async def test_university_own_test_is_read_from_its_own_score(
    client: Client, schoolgirl: uuid.UUID, neighbours: Neighbours
) -> None:
    await create_university_goal(client, "cu_dvi")
    neighbours.profile.scores = [
        world.exam_score("math", 90),
        world.exam_score("russian", 80),
        world.exam_score("informatics", 85),
        world.exam_score("internal:math", 70),
    ]

    result = (await client.get("/api/planning/admission")).json()["variants"][0]["result"]

    assert (result["total"], result["max_total_score"]) == (325, 400)
    assert gaps({"result": result}) == {"budget": -45}


async def test_admission_of_a_goal_without_programs_is_empty(client: Client, schoolgirl: uuid.UUID) -> None:
    await client.post("/api/planning/goal", json={"type": "exploration", "title": "Осмотреться"})

    assert (await client.get("/api/planning/admission")).json() == {"variants": []}


async def test_admission_needs_a_goal_and_a_profile(
    client: Client, schoolgirl: uuid.UUID, neighbours: Neighbours
) -> None:
    no_goal = await client.get("/api/planning/admission")
    await create_university_goal(client, "hse_se")
    neighbours.profile.answers.clear()
    no_profile = await client.get("/api/planning/admission")

    assert (no_goal.status_code, no_goal.json()["code"]) == (404, "goal_not_found")
    assert (no_profile.status_code, no_profile.json()["code"]) == (409, "profile_required")


# --- "what if" ---------------------------------------------------------------------------------------


async def test_what_if_shows_the_gap_of_every_program_before_and_after(
    client: Client, schoolgirl: uuid.UUID, neighbours: Neighbours
) -> None:
    neighbours.profile.onboard(schoolgirl, paid_tuition=True)
    await create_university_goal(client, "hse_se", "itmo_ai")
    scores(neighbours, math=85, russian=80, informatics=90)

    response = await client.post("/api/planning/what-if", json={"subject": "math", "delta": -15})

    assert response.status_code == 200
    body = response.json()
    assert (body["subject"], body["delta"], body["score_before"], body["score_after"]) == ("math", -15, 85, 70)
    hse, itmo = body["variants"]
    assert hse["label"] == "HSE · hse_se"
    assert [(c["funding"], c["gap"]) for c in hse["before"]["comparisons"]] == [("budget", -40), ("paid", 5)]
    assert [(c["funding"], c["gap"]) for c in hse["after"]["comparisons"]] == [("budget", -55), ("paid", -10)]
    assert [(c["funding"], c["gap"]) for c in itmo["after"]["comparisons"]] == [("budget", -50), ("paid", 0)]
    assert next(s for s in hse["after"]["subjects"] if s["subject"] == "math")["basis"] == "what_if"


async def test_what_if_writes_nothing(
    client: Client, schoolgirl: uuid.UUID, neighbours: Neighbours, db_session: AsyncSession
) -> None:
    await create_university_goal(client, "hse_se")
    scores(neighbours, math=85, russian=80, informatics=90)
    before = (await client.get("/api/planning/admission")).json()

    await client.post("/api/planning/what-if", json={"subject": "math", "delta": -15})

    assert (await client.get("/api/planning/admission")).json() == before
    assert [(s.subject, s.score) for s in neighbours.profile.scores] == [
        ("math", 85),
        ("russian", 80),
        ("informatics", 90),
    ]
    assert neighbours.profile.recorded_steps == []
    assert neighbours.events.recorded == []
    assert await db_session.scalar(select(func.count()).select_from(PlanVersionModel)) == 0
    assert await db_session.scalar(select(func.count()).select_from(StepModel)) == 0


async def test_what_if_moves_in_steps_of_five(client: Client, schoolgirl: uuid.UUID, neighbours: Neighbours) -> None:
    await create_university_goal(client, "hse_se")
    scores(neighbours, math=85)

    response = await client.post("/api/planning/what-if", json={"subject": "math", "delta": -7})

    assert (response.status_code, response.json()["code"]) == (422, "what_if_step")


async def test_what_if_needs_a_score_in_that_subject(
    client: Client, schoolgirl: uuid.UUID, neighbours: Neighbours
) -> None:
    await create_university_goal(client, "hse_se")

    response = await client.post("/api/planning/what-if", json={"subject": "math", "delta": 5})

    assert (response.status_code, response.json()["code"]) == (422, "what_if_no_score")


async def test_what_if_for_the_university_own_test(
    client: Client, schoolgirl: uuid.UUID, neighbours: Neighbours
) -> None:
    await create_university_goal(client, "cu_dvi")
    neighbours.profile.scores = [
        world.exam_score("math", 90),
        world.exam_score("russian", 80),
        world.exam_score("informatics", 85),
        world.exam_score("internal:math", 70),
    ]

    body = (
        await client.post("/api/planning/what-if", json={"subject": "math", "delta": 20, "exam_kind": "internal"})
    ).json()

    assert (body["score_before"], body["score_after"]) == (70, 90)
    assert (body["variants"][0]["before"]["total"], body["variants"][0]["after"]["total"]) == (325, 345)
