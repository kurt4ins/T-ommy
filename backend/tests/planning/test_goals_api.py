"""Goals and variants over HTTP: one active goal, up to four universities with four programs each."""

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from tests.planning.conftest import (
    FOUR_PROGRAMS,
    Client,
    Neighbours,
    accept,
    create_internship_goal,
    create_university_goal,
    propose,
    sign_in_as_someone_else,
)
from tests.planning.world import uid
from tnavigator.modules.planning.infrastructure.models import GoalVariantModel, PlanModel


async def test_goal_is_created_with_variants_in_the_order_of_preference(
    client: Client, schoolgirl: uuid.UUID, db_session: AsyncSession
) -> None:
    goal = await create_university_goal(client)

    assert (goal["type"], goal["status"], goal["title"]) == (
        "university",
        "active",
        "Поступить на программную инженерию",
    )
    assert [(v["program_id"], v["priority"], v["funding"]) for v in goal["variants"]] == [
        (str(uid(name)), index, "budget") for index, name in enumerate(FOUR_PROGRAMS, start=1)
    ]
    assert goal["variants"][0]["label"] == "ITMO · itmo_se"
    assert (await client.get("/api/planning/goal")).json() == goal
    plan = (await db_session.scalars(select(PlanModel))).one()
    assert (str(plan.goal_id), plan.accepted_version_id) == (goal["id"], None)


async def test_there_is_only_one_active_goal(client: Client, schoolgirl: uuid.UUID) -> None:
    await create_university_goal(client)

    response = await client.post("/api/planning/goal", json={"type": "exploration", "title": "Осмотреться"})

    assert response.status_code == 409
    assert response.json()["code"] == "goal_exists"


async def test_no_goal_yet(client: Client, schoolgirl: uuid.UUID) -> None:
    response = await client.get("/api/planning/goal")

    assert response.status_code == 404
    assert response.json()["code"] == "goal_not_found"


async def test_goal_needs_a_signed_in_person(client: Client) -> None:
    assert (await client.get("/api/planning/goal")).status_code == 401


async def test_goal_takes_at_most_four_universities(client: Client, schoolgirl: uuid.UUID) -> None:
    five = ("itmo_se", "hse_se", "mipt_ami", "cu_dvi", "u5_p1")

    response = await client.post(
        "/api/planning/goal", json={"type": "university", "title": "Цель", "program_ids": [str(uid(n)) for n in five]}
    )

    assert response.status_code == 422
    assert response.json()["code"] == "variant_limit"
    assert (await client.get("/api/planning/goal")).status_code == 404


async def test_goal_takes_at_most_four_programs_of_one_university(client: Client, schoolgirl: uuid.UUID) -> None:
    await create_university_goal(client, "hse_se", "hse_p2", "hse_p3", "hse_p4")

    response = await client.post("/api/planning/goal/variants", json={"program_id": str(uid("hse_p5"))})

    assert response.status_code == 422
    assert response.json()["code"] == "variant_limit"


async def test_sixteen_programs_of_four_universities_fit(
    client: Client, schoolgirl: uuid.UUID, neighbours: Neighbours
) -> None:
    await create_university_goal(client, "hse_se", "hse_p2", "hse_p3", "hse_p4", "itmo_se", "itmo_ai", "mipt_ami")

    response = await client.post("/api/planning/goal/variants", json={"program_id": str(uid("cu_dvi"))})

    assert response.status_code == 201
    assert len(response.json()["variants"]) == 8


async def test_program_must_be_in_the_catalog_and_only_once(client: Client, schoolgirl: uuid.UUID) -> None:
    unknown = await client.post(
        "/api/planning/goal", json={"type": "university", "title": "Цель", "program_ids": [str(uuid.uuid4())]}
    )
    twice = await client.post(
        "/api/planning/goal",
        json={"type": "university", "title": "Цель", "program_ids": [str(uid("hse_se")), str(uid("hse_se"))]},
    )

    assert (unknown.status_code, unknown.json()["code"]) == (422, "variant_invalid")
    assert (twice.status_code, twice.json()["code"]) == (422, "variant_invalid")


async def test_university_goal_does_not_take_an_internship_as_a_variant(client: Client, schoolgirl: uuid.UUID) -> None:
    await create_university_goal(client, "hse_se")

    response = await client.post("/api/planning/goal/variants", json={"opportunity_id": str(uid("tbank_internship"))})

    assert (response.status_code, response.json()["code"]) == (422, "variant_invalid")


async def test_paid_funding_can_be_chosen_for_a_variant(client: Client, schoolgirl: uuid.UUID) -> None:
    await create_university_goal(client, "hse_se")

    response = await client.post(
        "/api/planning/goal/variants", json={"program_id": str(uid("itmo_ai")), "funding": "paid"}
    )

    assert [(v["label"], v["funding"], v["priority"]) for v in response.json()["variants"]] == [
        ("HSE · hse_se", "budget", 1),
        ("ITMO · itmo_ai", "paid", 2),
    ]


async def test_internship_goal_takes_internships(client: Client, student: uuid.UUID) -> None:
    goal = await create_internship_goal(client)

    assert [(v["opportunity_id"], v["program_id"], v["funding"]) for v in goal["variants"]] == [
        (str(uid("tbank_internship")), None, None),
        (str(uid("yandex_internship")), None, None),
    ]
    assert goal["variants"][0]["label"] == "org · tbank_internship"


async def test_internship_goal_accepts_a_single_opportunity_id(client: Client, student: uuid.UUID) -> None:
    response = await client.post(
        "/api/planning/goal",
        json={"type": "internship", "title": "Стажировка", "opportunity_id": str(uid("tbank_internship"))},
    )

    assert response.status_code == 201
    assert len(response.json()["variants"]) == 1


async def test_internship_goal_does_not_take_a_course_or_a_program(client: Client, student: uuid.UUID) -> None:
    course = await client.post(
        "/api/planning/goal",
        json={"type": "internship", "title": "Стажировка", "opportunity_id": str(uid("course_python"))},
    )
    program = await client.post(
        "/api/planning/goal",
        json={"type": "internship", "title": "Стажировка", "program_ids": [str(uid("hse_se"))]},
    )

    assert (course.status_code, course.json()["code"]) == (422, "variant_invalid")
    assert (program.status_code, program.json()["code"]) == (422, "variant_invalid")


async def test_exploration_goal_has_no_variants(client: Client, schoolgirl: uuid.UUID) -> None:
    with_variant = await client.post(
        "/api/planning/goal",
        json={"type": "exploration", "title": "Осмотреться", "program_ids": [str(uid("hse_se"))]},
    )
    plain = await client.post("/api/planning/goal", json={"type": "exploration", "title": "Осмотреться"})

    assert (with_variant.status_code, with_variant.json()["code"]) == (422, "variant_invalid")
    assert plain.status_code == 201
    assert plain.json()["variants"] == []


async def test_goal_needs_a_title(client: Client, schoolgirl: uuid.UUID) -> None:
    response = await client.post("/api/planning/goal", json={"type": "exploration", "title": "  "})

    assert response.status_code == 422


async def test_removed_variant_leaves_the_goal_and_the_rest_close_ranks(
    client: Client, schoolgirl: uuid.UUID, db_session: AsyncSession
) -> None:
    goal = await create_university_goal(client)
    removed = goal["variants"][1]

    response = await client.delete(f"/api/planning/goal/variants/{removed['id']}")

    assert response.status_code == 200
    assert [(v["label"], v["priority"]) for v in response.json()["variants"]] == [
        ("ITMO · itmo_se", 1),
        ("HSE · hse_se", 2),
        ("MIPT · mipt_ami", 3),
    ]
    # The row stays, so that old versions of the plan keep their links.
    row = await db_session.get(GoalVariantModel, uuid.UUID(removed["id"]))
    assert row is not None
    assert row.status == "removed"


async def test_removed_program_can_be_added_again(client: Client, schoolgirl: uuid.UUID) -> None:
    goal = await create_university_goal(client, "hse_se", "itmo_ai")
    await client.delete(f"/api/planning/goal/variants/{goal['variants'][0]['id']}")

    response = await client.post("/api/planning/goal/variants", json={"program_id": str(uid("hse_se"))})

    assert response.status_code == 201
    assert [v["label"] for v in response.json()["variants"]] == ["ITMO · itmo_ai", "HSE · hse_se"]


async def test_unknown_variant_cannot_be_removed(client: Client, schoolgirl: uuid.UUID) -> None:
    await create_university_goal(client)

    response = await client.delete(f"/api/planning/goal/variants/{uuid.uuid4()}")

    assert (response.status_code, response.json()["code"]) == (404, "variant_not_found")


async def test_variants_are_reordered(client: Client, schoolgirl: uuid.UUID) -> None:
    goal = await create_university_goal(client, "hse_se", "itmo_ai", "mipt_ami")
    ids = [v["id"] for v in goal["variants"]]

    response = await client.put("/api/planning/goal/variants/order", json={"variant_ids": [ids[2], ids[0], ids[1]]})

    assert response.status_code == 200
    assert [v["label"] for v in response.json()["variants"]] == ["MIPT · mipt_ami", "HSE · hse_se", "ITMO · itmo_ai"]
    assert [v["priority"] for v in response.json()["variants"]] == [1, 2, 3]


async def test_reordering_must_name_every_variant_once(client: Client, schoolgirl: uuid.UUID) -> None:
    goal = await create_university_goal(client, "hse_se", "itmo_ai")

    response = await client.put("/api/planning/goal/variants/order", json={"variant_ids": [goal["variants"][0]["id"]]})

    assert (response.status_code, response.json()["code"]) == (422, "variant_invalid")


async def test_closed_goal_makes_room_for_a_new_one(client: Client, schoolgirl: uuid.UUID) -> None:
    await create_university_goal(client)

    closed = await client.post("/api/planning/goal/close", json={"status": "achieved"})

    assert closed.status_code == 200
    assert closed.json()["status"] == "achieved"
    assert (await client.get("/api/planning/goal")).status_code == 404
    assert (await client.post("/api/planning/goal", json={"type": "exploration", "title": "Дальше"})).status_code == 201


async def test_people_do_not_see_each_others_goals(
    client: Client, schoolgirl: uuid.UUID, neighbours: Neighbours
) -> None:
    await create_university_goal(client)

    await sign_in_as_someone_else(client, neighbours)

    assert (await client.get("/api/planning/goal")).status_code == 404


async def test_changing_variants_of_a_goal_with_an_accepted_plan_is_reported_as_an_event(
    client: Client, schoolgirl: uuid.UUID, neighbours: Neighbours
) -> None:
    goal = await create_university_goal(client, "hse_se", "itmo_ai")
    await client.post("/api/planning/goal/variants", json={"program_id": str(uid("itmo_se"))})
    assert neighbours.events.recorded == []  # nothing to rebuild yet

    await accept(client, (await propose(client))["versions"][0])
    await client.delete(f"/api/planning/goal/variants/{goal['variants'][1]['id']}")

    assert [(e["type"], e["origin"], e["program_id"], e["payload"]["action"]) for e in neighbours.events.recorded] == [
        ("goal_changed", "user", uid("itmo_ai"), "variant_removed")
    ]
    assert neighbours.events.recorded[0]["user_id"] == schoolgirl


async def test_fit_says_what_in_the_profile_keeps_the_person_from_each_internship(
    client: Client, schoolgirl: uuid.UUID
) -> None:
    ids = [uid("tbank_internship"), uid("meetup")]

    response = await client.get("/api/planning/fit", params={"opportunity_ids": [str(i) for i in ids]})

    assert response.status_code == 200, response.text
    assert response.json() == [
        {"opportunity_id": str(uid("tbank_internship")), "problems": ["она для студентов колледжей"]},
        {"opportunity_id": str(uid("meetup")), "problems": []},
    ]
