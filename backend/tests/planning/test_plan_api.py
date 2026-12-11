"""Plan versions over HTTP: strategies to compare, accepting with the version check, rejecting."""

import uuid
from datetime import date
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from tests.planning.conftest import (
    Client,
    Neighbours,
    accept,
    by_title,
    create_internship_goal,
    create_university_goal,
    propose,
    sign_in_as_someone_else,
)
from tests.planning.world import uid
from tnavigator.modules.planning.infrastructure.models import (
    PlanModel,
    PlanVersionModel,
    StepModel,
    StepVariantLinkModel,
)


def statuses(versions: list[dict[str, Any]]) -> dict[int, str]:
    return {v["number"]: v["status"] for v in versions}


async def all_versions(client: Client) -> list[dict[str, Any]]:
    versions: list[dict[str, Any]] = (await client.get("/api/planning/plan/versions")).json()
    return versions


async def test_three_strategies_are_proposed_for_a_university_goal(client: Client, schoolgirl: uuid.UUID) -> None:
    await create_university_goal(client)

    proposals = await propose(client)

    assert [(v["number"], v["strategy"], v["status"]) for v in proposals["versions"]] == [
        (1, "exams", "proposed"),
        (2, "olympiads", "proposed"),
        (3, "combined", "proposed"),
    ]
    assert proposals["skipped"] == []
    exams, olympiads, combined = proposals["versions"]
    assert set(by_title(exams)) == {"course_math", "course_informatics", "course_russian"}
    assert set(by_title(combined)) == set(by_title(exams)) | set(by_title(olympiads))
    assert all(v["based_on_number"] is None for v in proposals["versions"])


async def test_proposed_version_carries_what_the_comparison_needs(client: Client, schoolgirl: uuid.UUID) -> None:
    await create_university_goal(client)

    exams = (await propose(client))["versions"][0]

    assert exams["summary"] == "Через экзамены: шагов 3, до 12 ч в неделю, общих шагов 100%"
    metrics = exams["metrics"]
    assert (metrics["hours_per_week"], metrics["hours_per_week_capacity"]) == (12.0, 14)
    assert (metrics["money"], metrics["total_hours"]) == (0, 138)
    assert (metrics["steps_total"], metrics["shared_steps"], metrics["shared_step_share"]) == (3, 3, 1.0)
    assert [d["title"] for d in metrics["nearest_deadlines"]] == ["course_informatics", "course_math", "course_russian"]
    assert len(exams["diff"]["changed"]) == 3
    assert {c["kind"] for c in exams["diff"]["changed"]} == {"added"}


async def test_version_is_conditional_while_the_rules_of_the_admission_year_are_not_confirmed(
    client: Client, schoolgirl: uuid.UUID
) -> None:
    await create_university_goal(client, "hse_se")

    exams = (await propose(client, strategies=["exams"]))["versions"][0]

    assert exams["feasibility"] == "conditional"
    assert exams["metrics"]["unconfirmed_facts"] == [
        "hse_se: Условия 2028 года пока не подтверждены, расчёт по правилам 2026 года"
    ]
    assert exams["metrics"]["unconfirmed_fact_details"][0]["kind"] == "admission_rules"


async def test_version_is_confirmed_when_nothing_waits_for_confirmation(client: Client, student: uuid.UUID) -> None:
    await create_internship_goal(client)

    version = (await propose(client))["versions"][0]

    assert (version["strategy"], version["feasibility"]) == ("combined", "confirmed")
    assert version["metrics"]["unconfirmed_facts"] == []


async def test_shared_step_is_stored_once_with_the_variants_it_serves(
    client: Client, schoolgirl: uuid.UUID, db_session: AsyncSession
) -> None:
    goal = await create_university_goal(client)
    variants = {v["label"]: v["id"] for v in goal["variants"]}

    olympiads = (await propose(client, strategies=["olympiads"]))["versions"][0]

    final = by_title(olympiads)["olymp_vp_final"]
    assert set(final["serves_variant_ids"]) == {variants["HSE · hse_se"], variants["ITMO · itmo_se"]}
    assert final["priority"] == 20
    assert by_title(olympiads)["olymp_itmo"]["priority"] == 10
    links = await db_session.scalars(
        select(StepVariantLinkModel).where(StepVariantLinkModel.step_id == uuid.UUID(final["id"]))
    )
    assert {(str(link.goal_variant_id), link.outcome_id) for link in links} == {
        (variants["HSE · hse_se"], uid("outcome.vp.bvi")),
        (variants["ITMO · itmo_se"], uid("outcome.vp.100.itmo")),
    }
    edges = {(e["from_step_id"], e["to_step_id"], e["reason"]) for e in olympiads["edges"]}
    assert (by_title(olympiads)["olymp_vp_qualifying"]["id"], final["id"], "next_stage") in edges
    assert (by_title(olympiads)["course_algorithms"]["id"], final["id"], "requirement") in edges


async def test_strategies_share_the_steps_of_the_plan(
    client: Client, schoolgirl: uuid.UUID, db_session: AsyncSession
) -> None:
    await create_university_goal(client)

    exams, _, combined = (await propose(client))["versions"]

    assert by_title(exams)["course_math"]["id"] == by_title(combined)["course_math"]["id"]
    assert len(list(await db_session.scalars(select(StepModel)))) == len(combined["steps"])


async def test_plan_shows_the_accepted_version_and_the_ones_that_wait(client: Client, schoolgirl: uuid.UUID) -> None:
    await create_university_goal(client)
    empty = (await client.get("/api/planning/plan")).json()
    proposals = await propose(client)

    plan = (await client.get("/api/planning/plan")).json()

    assert empty == {"accepted": None, "proposed": []}
    assert plan["accepted"] is None
    assert plan["proposed"] == proposals["versions"]


async def test_new_proposals_replace_the_undecided_ones(client: Client, schoolgirl: uuid.UUID) -> None:
    await create_university_goal(client)
    await propose(client)

    again = await propose(client, strategies=["exams"])

    assert [v["number"] for v in again["versions"]] == [4]
    assert statuses(await all_versions(client)) == {1: "superseded", 2: "superseded", 3: "superseded", 4: "proposed"}
    proposed = (await client.get("/api/planning/plan/versions", params={"status": "proposed"})).json()
    assert [v["number"] for v in proposed] == [4]


async def test_strategy_that_repeats_another_or_is_empty_is_skipped(client: Client, schoolgirl: uuid.UUID) -> None:
    await create_university_goal(client, "mipt_ami")  # no olympiad gives 100 points there, only extra points

    # The olympiad whose registration is over would come back as next season's: it is left out here too.
    without = [str(uid("volunteer_points")), str(uid("olymp_past"))]
    proposals = await propose(client, exclude_opportunity_ids=without)

    assert [v["strategy"] for v in proposals["versions"]] == ["exams"]
    assert [(s["strategy"], s["reason"]) for s in proposals["skipped"]] == [
        ("olympiads", "empty"),
        ("combined", "duplicate"),
    ]


async def test_plan_that_does_not_fit_the_hours_is_not_stored_and_comes_with_the_choices(
    client: Client, schoolgirl: uuid.UUID, neighbours: Neighbours, db_session: AsyncSession
) -> None:
    neighbours.profile.onboard(schoolgirl, hours=6)
    await create_university_goal(client)

    proposals = await propose(client, strategies=["combined"])

    assert proposals["versions"] == []
    skipped = proposals["skipped"][0]
    assert (skipped["strategy"], skipped["reason"]) == ("combined", "invalid")
    assert {e["code"] for e in skipped["errors"]} == {"week_overload"}
    assert skipped["errors"][0]["details"]["options"] == ["remove_variant", "replace_step", "add_hours"]
    assert skipped["errors"][0]["details"]["capacity"] == 6
    assert list(await db_session.scalars(select(PlanVersionModel))) == []
    assert list(await db_session.scalars(select(StepModel))) == []


async def test_adding_hours_makes_the_same_plan_fit(
    client: Client, schoolgirl: uuid.UUID, neighbours: Neighbours
) -> None:
    neighbours.profile.onboard(schoolgirl, hours=6)
    await create_university_goal(client)

    proposals = await propose(client, strategies=["combined"], hours_per_week=14)

    assert [v["strategy"] for v in proposals["versions"]] == ["combined"]
    assert proposals["versions"][0]["metrics"]["hours_per_week_capacity"] == 14


async def test_draft_is_built_and_checked_without_storing_anything(
    client: Client, schoolgirl: uuid.UUID, neighbours: Neighbours, db_session: AsyncSession
) -> None:
    neighbours.profile.onboard(schoolgirl, hours=6)
    await create_university_goal(client)

    tight = (await client.post("/api/planning/plan/draft", json={"strategy": "combined"})).json()
    roomy = (await client.post("/api/planning/plan/draft", json={"strategy": "combined", "hours_per_week": 14})).json()

    assert {e["code"] for e in tight["errors"]} == {"week_overload"}
    assert roomy["errors"] == []
    assert len(roomy["steps"]) == 8
    assert all(step["step_id"] is None for step in roomy["steps"])
    assert list(await db_session.scalars(select(PlanVersionModel))) == []
    assert list(await db_session.scalars(select(StepModel))) == []


async def test_candidates_can_be_named_explicitly(client: Client, schoolgirl: uuid.UUID) -> None:
    await create_university_goal(client, "hse_se")
    only = [str(uid(name)) for name in ("course_math", "course_russian")]

    proposals = await propose(client, strategies=["exams"], opportunity_ids=only)

    assert set(by_title(proposals["versions"][0])) == {
        "course_math",
        "course_russian",
        "Подготовка к экзамену: информатика",
    }


async def test_subject_without_a_course_is_prepared_for_on_ones_own(
    client: Client, schoolgirl: uuid.UUID, db_session: AsyncSession
) -> None:
    goal = await create_university_goal(client, "hse_se", "itmo_se")
    only = [str(uid(name)) for name in ("course_math", "course_russian")]

    version = (await propose(client, strategies=["exams"], opportunity_ids=only))["versions"][0]
    await accept(client, version)

    own = by_title(version)["Подготовка к экзамену: информатика"]
    assert (own["kind"], own["opportunity_id"], own["hours_planned"]) == ("exam_prep", None, 0)
    # Both programs ask for informatics, so the step is a shared node like any other.
    assert set(own["serves_variant_ids"]) == {v["id"] for v in goal["variants"]}
    assert own["priority"] == 20
    assert version["metrics"]["uncovered"] == []
    assert version["metrics"]["hours_unknown"] == [own["id"]]  # nothing is made up about the effort
    assert (await client.get(f"/api/planning/plan/versions/{version['id']}/validation")).json() == []
    # The same step is found again by the next build instead of being created twice.
    again = (await propose(client, strategies=["exams"], opportunity_ids=only))["versions"][0]
    assert by_title(again)["Подготовка к экзамену: информатика"]["id"] == own["id"]
    assert len(list(await db_session.scalars(select(StepModel)))) == 3


async def test_course_from_the_catalog_is_preferred_to_preparing_alone(client: Client, schoolgirl: uuid.UUID) -> None:
    await create_university_goal(client, "hse_se")

    version = (await propose(client, strategies=["exams"]))["versions"][0]

    assert all(step["kind"] != "exam_prep" for step in version["steps"])


async def test_exploration_goal_gets_light_steps_and_follows_the_feed_reactions(
    client: Client, schoolgirl: uuid.UUID, neighbours: Neighbours
) -> None:
    from tnavigator.modules.profile import interface as profile  # noqa: PLC0415

    neighbours.profile.reactions = {
        uid("meetup"): profile.Reaction.DISLIKE,
        uid("course_russian"): profile.Reaction.LIKE,
    }
    await client.post("/api/planning/goal", json={"type": "exploration", "title": "Осмотреться"})

    version = (await propose(client))["versions"][0]

    assert version["strategy"] == "custom"
    assert len(version["steps"]) == 3
    assert "meetup" not in by_title(version)
    assert "course_russian" in by_title(version)
    assert all(step["serves_variant_ids"] == [] for step in version["steps"])


async def test_proposing_needs_a_goal_and_a_profile(
    client: Client, schoolgirl: uuid.UUID, neighbours: Neighbours
) -> None:
    no_goal = await client.post("/api/planning/plan/versions", json={})
    await create_university_goal(client)
    neighbours.profile.answers.clear()
    no_profile = await client.post("/api/planning/plan/versions", json={})

    assert (no_goal.status_code, no_goal.json()["code"]) == (404, "goal_not_found")
    assert (no_profile.status_code, no_profile.json()["code"]) == (409, "profile_required")


# --- accepting and rejecting ------------------------------------------------------------------------------


async def test_accepted_version_becomes_the_plan_and_the_other_strategies_are_superseded(
    client: Client, schoolgirl: uuid.UUID, db_session: AsyncSession
) -> None:
    await create_university_goal(client)
    exams, _, _ = (await propose(client))["versions"]

    accepted = await accept(client, exams)

    assert accepted["status"] == "accepted"
    assert statuses(await all_versions(client)) == {1: "accepted", 2: "superseded", 3: "superseded"}
    plan = (await client.get("/api/planning/plan")).json()
    assert (plan["accepted"]["id"], plan["proposed"]) == (exams["id"], [])
    assert str((await db_session.scalars(select(PlanModel))).one().accepted_version_id) == exams["id"]


async def test_accepting_the_same_version_twice_changes_nothing(client: Client, schoolgirl: uuid.UUID) -> None:
    await create_university_goal(client)
    exams = (await propose(client))["versions"][0]
    await accept(client, exams)

    again = await client.post(f"/api/planning/plan/versions/{exams['id']}/accept", json={"based_on_number": None})

    assert again.status_code == 200
    assert statuses(await all_versions(client)) == {1: "accepted", 2: "superseded", 3: "superseded"}


async def test_accept_is_refused_when_the_accepted_version_has_changed_since(
    client: Client, schoolgirl: uuid.UUID
) -> None:
    await create_university_goal(client)
    first = (await propose(client, strategies=["exams"]))["versions"][0]
    await accept(client, first)
    second = (await propose(client, strategies=["combined"]))["versions"][0]

    # The page was opened before the first version was accepted: it still says "nothing accepted".
    response = await client.post(f"/api/planning/plan/versions/{second['id']}/accept", json={"based_on_number": None})

    assert (response.status_code, response.json()["code"]) == (409, "plan_version_stale")
    assert second["based_on_number"] == 1
    assert statuses(await all_versions(client)) == {1: "accepted", 2: "proposed"}
    assert (await accept(client, second, based_on_number=1))["status"] == "accepted"
    assert statuses(await all_versions(client)) == {1: "superseded", 2: "accepted"}


async def test_proposal_built_on_an_older_accepted_version_cannot_be_accepted(
    client: Client, schoolgirl: uuid.UUID, db_session: AsyncSession
) -> None:
    await create_university_goal(client)
    exams, olympiads, _ = (await propose(client))["versions"]
    await accept(client, exams)
    # Somebody put the superseded proposal back on the table; it was built when nothing was accepted.
    row = await db_session.get(PlanVersionModel, uuid.UUID(olympiads["id"]))
    assert row is not None
    row.status = "proposed"
    await db_session.commit()

    response = await client.post(f"/api/planning/plan/versions/{olympiads['id']}/accept", json={"based_on_number": 1})

    assert (response.status_code, response.json()["code"]) == (409, "plan_version_stale")


async def test_rejected_or_superseded_version_cannot_be_accepted(client: Client, schoolgirl: uuid.UUID) -> None:
    await create_university_goal(client)
    exams, olympiads, _ = (await propose(client))["versions"]
    await client.post(f"/api/planning/plan/versions/{exams['id']}/reject")

    response = await client.post(f"/api/planning/plan/versions/{exams['id']}/accept", json={"based_on_number": None})

    assert (response.status_code, response.json()["code"]) == (409, "plan_version_not_proposed")
    assert (await accept(client, olympiads))["status"] == "accepted"


async def test_version_is_checked_again_when_it_is_accepted(
    client: Client, schoolgirl: uuid.UUID, neighbours: Neighbours
) -> None:
    await create_university_goal(client)
    exams = (await propose(client, strategies=["exams"]))["versions"][0]
    neighbours.catalog.change("course_math", deadline_on=date(2027, 4, 30))  # the source changed in between

    response = await client.post(f"/api/planning/plan/versions/{exams['id']}/accept", json={"based_on_number": None})
    errors = (await client.get(f"/api/planning/plan/versions/{exams['id']}/validation")).json()

    assert (response.status_code, response.json()["code"]) == (422, "plan_invalid")
    assert [(e["code"], e["step_key"], e["details"]) for e in errors] == [
        ("deadline_changed", by_title(exams)["course_math"]["id"], {"plan": "2027-05-30", "catalog": "2027-04-30"})
    ]
    assert statuses(await all_versions(client)) == {1: "proposed"}


async def test_valid_version_has_no_validation_errors(client: Client, schoolgirl: uuid.UUID) -> None:
    await create_university_goal(client)
    exams = (await propose(client, strategies=["exams"]))["versions"][0]

    assert (await client.get(f"/api/planning/plan/versions/{exams['id']}/validation")).json() == []


async def test_rejected_version_leaves_the_accepted_one_in_place(client: Client, schoolgirl: uuid.UUID) -> None:
    await create_university_goal(client)
    await accept(client, (await propose(client, strategies=["exams"]))["versions"][0])
    combined = (await propose(client, strategies=["combined"]))["versions"][0]

    rejected = await client.post(f"/api/planning/plan/versions/{combined['id']}/reject")
    again = await client.post(f"/api/planning/plan/versions/{combined['id']}/reject")

    assert (rejected.status_code, rejected.json()["status"]) == (200, "rejected")
    assert again.status_code == 200
    assert statuses(await all_versions(client)) == {1: "accepted", 2: "rejected"}
    assert (await client.get("/api/planning/plan")).json()["accepted"]["number"] == 1


async def test_accepted_version_cannot_be_rejected(client: Client, schoolgirl: uuid.UUID) -> None:
    await create_university_goal(client)
    exams = await accept(client, (await propose(client, strategies=["exams"]))["versions"][0])

    response = await client.post(f"/api/planning/plan/versions/{exams['id']}/reject")

    assert (response.status_code, response.json()["code"]) == (409, "plan_version_not_proposed")


async def test_people_cannot_read_or_decide_on_each_others_versions(
    client: Client, schoolgirl: uuid.UUID, neighbours: Neighbours
) -> None:
    await create_university_goal(client)
    exams = (await propose(client, strategies=["exams"]))["versions"][0]
    step_id = exams["steps"][0]["id"]

    await sign_in_as_someone_else(client, neighbours)

    path = f"/api/planning/plan/versions/{exams['id']}"
    assert (await client.get(path)).status_code == 404
    assert (await client.get(f"{path}/validation")).status_code == 404
    assert (await client.post(f"{path}/accept", json={"based_on_number": None})).status_code == 404
    assert (await client.post(f"{path}/reject")).status_code == 404
    assert (await client.get(f"/api/planning/steps/{step_id}")).status_code == 404
    assert (await client.post(f"/api/planning/steps/{step_id}/status", json={"status": "done"})).status_code == 404


async def test_one_version_is_read_by_its_id(client: Client, schoolgirl: uuid.UUID) -> None:
    await create_university_goal(client)
    exams = (await propose(client, strategies=["exams"]))["versions"][0]

    assert (await client.get(f"/api/planning/plan/versions/{exams['id']}")).json() == exams
    assert (await client.get(f"/api/planning/plan/versions/{uuid.uuid4()}")).status_code == 404
