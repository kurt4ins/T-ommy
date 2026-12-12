"""The module's interface the way the agents and accompaniment call it: rebuilding after an event, proposing."""

import uuid
from datetime import date
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from tests.planning.conftest import Client, Neighbours, accept, by_title, create_university_goal, propose
from tests.planning.world import uid
from tnavigator.modules.planning import interface as planning
from tnavigator.modules.planning.infrastructure.models import PlanModel

type Steps = dict[str, dict[str, Any]]


async def accepted_plan(client: Client, session: AsyncSession, strategy: str = "combined") -> tuple[uuid.UUID, Steps]:
    await create_university_goal(client)
    version = (await propose(client, strategies=[strategy]))["versions"][0]
    await accept(client, version)
    plan = (await session.scalars(select(PlanModel))).one()
    return plan.id, by_title(version)


async def mark(client: Client, step: dict[str, Any], status: str) -> None:
    response = await client.post(f"/api/planning/steps/{step['id']}/status", json={"status": status})
    assert response.status_code == 200


def changed(version: planning.PlanVersion, kind: str) -> list[str]:
    assert version.diff is not None
    return [c["title"] for c in version.diff["changed"] if c["kind"] == kind]


def weeks(version: planning.PlanVersion) -> dict[str, tuple[str, str]]:
    return {s.title: (s.week_start.isoformat(), s.week_end.isoformat()) for s in version.steps}


async def versions(client: Client) -> dict[int, str]:
    return {v["number"]: v["status"] for v in (await client.get("/api/planning/plan/versions")).json()}


# --- rebuilding after an event ------------------------------------------------------------------------------


async def test_moved_deadline_is_applied_at_once_and_touches_only_that_step(
    client: Client, schoolgirl: uuid.UUID, neighbours: Neighbours, db_session: AsyncSession
) -> None:
    plan_id, before = await accepted_plan(client, db_session)
    neighbours.catalog.change("course_math", deadline_on=date(2027, 5, 10))
    event_id = await neighbours.events.record_event(db_session, type="deadline_moved", origin="system")

    outcome = await planning.replan(
        db_session,
        plan_id,
        planning.ReplanEvent("deadline_moved", opportunity_id=uid("course_math")),
        trigger_event_id=event_id,
        source_url="https://example.com/course",
    )
    await db_session.commit()

    version = outcome.version
    assert outcome.resolution is planning.ReplanResolution.AUTO_APPLIED
    assert version is not None
    assert (version.number, version.status, version.based_on_number) == (2, planning.PlanVersionStatus.ACCEPTED, 1)
    assert version.trigger_event_id == event_id
    assert version.diff is not None
    assert (version.diff["reason"], version.diff["source_url"]) == ("Сдвинулся срок", "https://example.com/course")
    assert changed(version, "moved") == ["course_math"]
    assert len(version.diff["kept"]) == 7
    assert weeks(version) == {title: (s["week_start"], s["week_end"]) for title, s in before.items()}
    assert {s.title: s.deadline_on for s in version.steps}["course_math"] == date(2027, 5, 10)
    assert version.summary == "Сдвинулся срок. Добавлено шагов: 0, убрано: 0, перенесено: 1, без изменений: 7"
    assert await versions(client) == {1: "superseded", 2: "accepted"}
    assert (await client.get("/api/planning/plan")).json()["accepted"]["number"] == 2


async def test_event_that_changes_nothing_stores_nothing(
    client: Client, schoolgirl: uuid.UUID, db_session: AsyncSession
) -> None:
    plan_id, _ = await accepted_plan(client, db_session)

    outcome = await planning.replan(
        db_session, plan_id, planning.ReplanEvent("deadline_moved", opportunity_id=uid("course_math"))
    )

    assert (outcome.resolution, outcome.version, outcome.errors) == (planning.ReplanResolution.NO_CHANGE, None, ())
    assert await versions(client) == {1: "accepted"}


async def test_plan_without_an_accepted_version_is_not_rebuilt(
    client: Client, schoolgirl: uuid.UUID, db_session: AsyncSession
) -> None:
    await create_university_goal(client)
    await propose(client, strategies=["exams"])
    plan = (await db_session.scalars(select(PlanModel))).one()

    outcome = await planning.replan(db_session, plan.id, planning.ReplanEvent("time_changed"))

    assert outcome.resolution is planning.ReplanResolution.NO_CHANGE
    assert await versions(client) == {1: "proposed"}


async def test_moved_dates_wait_for_the_person_when_auto_apply_is_off(
    client: Client, schoolgirl: uuid.UUID, neighbours: Neighbours, db_session: AsyncSession
) -> None:
    plan_id, _ = await accepted_plan(client, db_session)
    neighbours.catalog.change("course_math", deadline_on=date(2027, 5, 10))

    outcome = await planning.replan(
        db_session,
        plan_id,
        planning.ReplanEvent("deadline_moved", opportunity_id=uid("course_math")),
        auto_apply=False,
    )
    await db_session.commit()

    assert outcome.resolution is planning.ReplanResolution.PROPOSED
    assert await versions(client) == {1: "accepted", 2: "proposed"}


async def test_failed_step_changes_the_route_and_the_person_decides(
    client: Client, schoolgirl: uuid.UUID, db_session: AsyncSession
) -> None:
    plan_id, steps = await accepted_plan(client, db_session, "olympiads")
    await mark(client, steps["course_algorithms"], "done")
    await mark(client, steps["olymp_vp_final"], "in_progress")
    await mark(client, steps["olymp_vp_qualifying"], "failed")  # the final is out of reach now

    outcome = await planning.replan(
        db_session,
        plan_id,
        planning.ReplanEvent("step_result", step_id=uuid.UUID(steps["olymp_vp_qualifying"]["id"])),
    )
    await db_session.commit()

    version = outcome.version
    assert outcome.resolution is planning.ReplanResolution.PROPOSED
    assert version is not None
    assert changed(version, "removed") == []
    assert changed(version, "not_needed") == ["olymp_vp_final"]
    assert {s.title: s.status.value for s in version.steps} == {
        "course_algorithms": "done",  # done steps stay, whatever happens to the route
        "olymp_vp_qualifying": "failed",  # and so does what was tried
        "olymp_itmo": "planned",
        "volunteer_points": "planned",
    }
    assert weeks(version)["olymp_itmo"] == (steps["olymp_itmo"]["week_start"], steps["olymp_itmo"]["week_end"])
    assert version.metrics is not None
    assert version.metrics["preserved_progress"] == {
        "done_before": 1, "done_kept": 1, "in_progress_before": 1, "in_progress_kept": 0, "share": 1.0,
    }  # fmt: skip
    assert await versions(client) == {1: "accepted", 2: "proposed"}
    # Nothing happens to the step in progress until the person agrees.
    final = (await client.get(f"/api/planning/steps/{steps['olymp_vp_final']['id']}")).json()
    assert final["status"] == "in_progress"


async def test_step_in_progress_becomes_not_needed_when_the_new_version_is_accepted(
    client: Client, schoolgirl: uuid.UUID, db_session: AsyncSession
) -> None:
    plan_id, steps = await accepted_plan(client, db_session, "olympiads")
    await mark(client, steps["course_algorithms"], "done")
    await mark(client, steps["olymp_vp_final"], "in_progress")
    await mark(client, steps["olymp_vp_qualifying"], "failed")
    outcome = await planning.replan(
        db_session,
        plan_id,
        planning.ReplanEvent("step_result", step_id=uuid.UUID(steps["olymp_vp_qualifying"]["id"])),
    )
    await db_session.commit()
    assert outcome.version is not None

    response = await client.post(
        f"/api/planning/plan/versions/{outcome.version.id}/accept", json={"based_on_number": 1}
    )

    assert response.status_code == 200
    by_id = {title: (await client.get(f"/api/planning/steps/{s['id']}")).json() for title, s in steps.items()}
    assert {title: s["status"] for title, s in by_id.items()} == {
        "course_algorithms": "done",
        "olymp_vp_qualifying": "failed",
        "olymp_vp_final": "not_needed",
        "olymp_itmo": "planned",
        "volunteer_points": "planned",
    }
    assert await versions(client) == {1: "superseded", 2: "accepted"}


async def test_rejected_rebuild_leaves_the_step_in_progress(
    client: Client, schoolgirl: uuid.UUID, db_session: AsyncSession
) -> None:
    plan_id, steps = await accepted_plan(client, db_session, "olympiads")
    await mark(client, steps["olymp_vp_final"], "in_progress")
    await mark(client, steps["olymp_vp_qualifying"], "failed")
    outcome = await planning.replan(
        db_session,
        plan_id,
        planning.ReplanEvent("step_result", step_id=uuid.UUID(steps["olymp_vp_qualifying"]["id"])),
    )
    await db_session.commit()
    assert outcome.version is not None

    await client.post(f"/api/planning/plan/versions/{outcome.version.id}/reject")

    final = (await client.get(f"/api/planning/steps/{steps['olymp_vp_final']['id']}")).json()
    assert final["status"] == "in_progress"
    assert await versions(client) == {1: "accepted", 2: "rejected"}


async def test_proposal_goes_stale_when_another_rebuild_is_applied_first(
    client: Client, schoolgirl: uuid.UUID, neighbours: Neighbours, db_session: AsyncSession
) -> None:
    plan_id, _ = await accepted_plan(client, db_session)
    neighbours.catalog.change("course_math", deadline_on=date(2027, 5, 10))
    waiting = await planning.replan(
        db_session,
        plan_id,
        planning.ReplanEvent("deadline_moved", opportunity_id=uid("course_math")),
        auto_apply=False,
    )
    neighbours.catalog.change("olymp_itmo", deadline_on=date(2027, 2, 20))
    applied = await planning.replan(
        db_session, plan_id, planning.ReplanEvent("deadline_moved", opportunity_id=uid("olymp_itmo"))
    )
    await db_session.commit()
    assert waiting.version is not None
    assert applied.resolution is planning.ReplanResolution.AUTO_APPLIED

    with pytest.raises(planning.PlanVersionStaleError):
        await planning.accept_version(db_session, schoolgirl, waiting.version.id, based_on_number=1)
    await db_session.rollback()  # the refused call holds the plan's row lock until its transaction ends
    response = await client.post(
        f"/api/planning/plan/versions/{waiting.version.id}/accept", json={"based_on_number": 3}
    )

    assert (response.status_code, response.json()["code"]) == (409, "plan_version_stale")
    assert await versions(client) == {1: "superseded", 2: "superseded", 3: "accepted"}


async def test_less_time_than_the_plan_needs_proposes_a_lighter_plan_and_names_the_other_ways_out(
    client: Client, schoolgirl: uuid.UUID, neighbours: Neighbours, db_session: AsyncSession
) -> None:
    plan_id, steps = await accepted_plan(client, db_session)
    await mark(client, steps["olymp_vp_qualifying"], "done")
    neighbours.profile.onboard(schoolgirl, hours=7)

    outcome = await planning.replan(
        db_session, plan_id, planning.ReplanEvent("time_changed", payload={"hours_per_week": 7})
    )
    await db_session.commit()

    version = outcome.version
    assert outcome.resolution is planning.ReplanResolution.PROPOSED  # never applied without the person
    assert version is not None
    assert version.metrics is not None
    overload = version.metrics["overload"]
    assert overload["capacity"] == 7
    assert overload["options"] == ["remove_variant", "replace_step", "add_hours"]
    assert overload["enough_hours_per_week"] == 8
    assert overload["dropped"]
    assert set(changed(version, "removed")) >= set(overload["dropped"])
    assert version.summary is not None
    assert "В 7 ч в неделю прежний план не помещается" in version.summary
    # What is left fits the week, and what was done is still there.
    assert version.metrics["hours_per_week"] <= 7
    assert {s.title: s.status.value for s in version.steps}["olymp_vp_qualifying"] == "done"
    assert (await client.get(f"/api/planning/plan/versions/{version.id}/validation")).json() == []
    accepted = await client.post(f"/api/planning/plan/versions/{version.id}/accept", json={"based_on_number": 1})
    assert accepted.status_code == 200, accepted.text


async def test_plan_that_cannot_be_made_lighter_is_reported_and_nothing_is_stored(
    client: Client, schoolgirl: uuid.UUID, db_session: AsyncSession
) -> None:
    plan_id, steps = await accepted_plan(client, db_session, "exams")
    for step in steps.values():
        await mark(client, step, "in_progress")  # started work is never taken out by the code

    outcome = await planning.replan(
        db_session, plan_id, planning.ReplanEvent("time_changed", payload={"hours_per_week": 1})
    )

    assert (outcome.resolution, outcome.version) == (planning.ReplanResolution.INVALID, None)
    assert {e.code for e in outcome.errors} == {planning.PlanErrorCode.WEEK_OVERLOAD}
    assert outcome.errors[0].details["capacity"] == 1
    assert await versions(client) == {1: "accepted"}


async def test_newer_rebuild_replaces_the_one_that_was_waiting(
    client: Client, schoolgirl: uuid.UUID, neighbours: Neighbours, db_session: AsyncSession
) -> None:
    plan_id, steps = await accepted_plan(client, db_session, "olympiads")
    failed = planning.ReplanEvent("step_result", step_id=uuid.UUID(steps["olymp_vp_qualifying"]["id"]))
    await mark(client, steps["olymp_vp_qualifying"], "failed")
    first = await planning.replan(db_session, plan_id, failed)
    again = await planning.replan(db_session, plan_id, failed)  # the same event delivered twice
    await db_session.commit()
    assert first.version is not None
    assert again.version is not None
    assert again.version.id == first.version.id
    assert await versions(client) == {1: "accepted", 2: "proposed"}

    # The source moves a date. The waiting proposal was built before that and would no longer pass the check.
    neighbours.catalog.change("olymp_itmo", deadline_on=date(2027, 2, 20))
    newer = await planning.replan(
        db_session, plan_id, planning.ReplanEvent("deadline_moved", opportunity_id=uid("olymp_itmo"))
    )
    await db_session.commit()

    assert newer.resolution is planning.ReplanResolution.PROPOSED
    assert newer.version is not None
    assert await versions(client) == {1: "accepted", 2: "superseded", 3: "proposed"}
    assert "olymp_vp_final" in changed(newer.version, "removed")
    assert changed(newer.version, "moved") == ["olymp_itmo"]
    stale = await client.post(f"/api/planning/plan/versions/{first.version.id}/accept", json={"based_on_number": 1})
    assert (stale.status_code, stale.json()["code"]) == (409, "plan_version_not_proposed")


async def test_route_of_light_steps_stays_as_it_is_when_an_event_changes_nothing(
    client: Client, schoolgirl: uuid.UUID, db_session: AsyncSession
) -> None:
    await client.post("/api/planning/goal", json={"type": "exploration", "title": "Осмотреться"})
    version = (await propose(client))["versions"][0]
    await accept(client, version)
    plan = (await db_session.scalars(select(PlanModel))).one()

    untouched = await planning.replan(db_session, plan.id, planning.ReplanEvent("rule_changed"))
    await mark(client, version["steps"][0], "done")
    after_progress = await planning.replan(db_session, plan.id, planning.ReplanEvent("step_result"))

    assert untouched.resolution is planning.ReplanResolution.NO_CHANGE
    assert after_progress.resolution is planning.ReplanResolution.NO_CHANGE
    assert await versions(client) == {1: "accepted"}


async def test_removed_variant_takes_its_own_steps_out_and_keeps_the_shared_ones(
    client: Client, schoolgirl: uuid.UUID, neighbours: Neighbours, db_session: AsyncSession
) -> None:
    goal = await create_university_goal(client, "hse_se", "itmo_ai")
    await accept(client, (await propose(client, strategies=["olympiads"]))["versions"][0])
    plan = (await db_session.scalars(select(PlanModel))).one()
    itmo = next(v for v in goal["variants"] if v["label"] == "ITMO · itmo_ai")

    removed = await client.delete(f"/api/planning/goal/variants/{itmo['id']}")
    outcome = await planning.replan(db_session, plan.id, planning.ReplanEvent("goal_changed"))

    assert removed.status_code == 200
    told = neighbours.events.recorded[-1]
    assert (told["type"], told["payload"]["action"], told["payload"]["plan_id"]) == (
        "goal_changed", "variant_removed", str(plan.id),
    )  # fmt: skip
    assert outcome.resolution is planning.ReplanResolution.PROPOSED
    assert outcome.version is not None
    assert changed(outcome.version, "removed") == ["olymp_itmo"]
    assert {"olymp_vp_final", "olymp_vp_qualifying", "course_algorithms"} <= set(weeks(outcome.version))


async def test_plans_that_use_an_opportunity_or_a_program_are_found(
    client: Client, schoolgirl: uuid.UUID, db_session: AsyncSession
) -> None:
    plan_id, _ = await accepted_plan(client, db_session, "exams")

    by_opportunity = await planning.find_plan_ids_affected_by(db_session, opportunity_ids=[uid("course_math")])
    by_program = await planning.find_plan_ids_affected_by(db_session, program_ids=[uid("hse_se")])
    unused = await planning.find_plan_ids_affected_by(
        db_session, opportunity_ids=[uid("olymp_itmo")], program_ids=[uid("u5_p1")]
    )

    assert (by_opportunity, by_program, unused) == ([plan_id], [plan_id], [])
    assert await planning.get_plan_owner(db_session, plan_id) == schoolgirl


# --- proposing, the way the route agent does it ----------------------------------------------------------------


async def test_agent_proposes_a_version_with_its_own_words(
    client: Client, schoolgirl: uuid.UUID, db_session: AsyncSession
) -> None:
    await create_university_goal(client)

    version = await planning.propose_version(
        db_session,
        schoolgirl,
        strategy=planning.Strategy.EXAMS,
        summary="Спокойный путь через экзамены",
        risk="Проходной балл на бюджет растёт третий год подряд",
    )
    await db_session.commit()

    assert (version.number, version.status, version.summary) == (
        1, planning.PlanVersionStatus.PROPOSED, "Спокойный путь через экзамены",
    )  # fmt: skip
    assert version.metrics is not None
    assert version.metrics["risk"] == "Проходной балл на бюджет растёт третий год подряд"
    stored = (await client.get(f"/api/planning/plan/versions/{version.id}")).json()
    assert stored["metrics"]["risk"] == version.metrics["risk"]
    assert await planning.get_accepted_version(db_session, schoolgirl) is None  # nothing is accepted yet
    assert [v.id for v in await planning.list_versions(db_session, schoolgirl)] == [version.id]


async def test_plan_that_does_not_pass_the_check_is_never_stored(
    client: Client, schoolgirl: uuid.UUID, neighbours: Neighbours, db_session: AsyncSession
) -> None:
    neighbours.profile.onboard(schoolgirl, hours=6)
    await create_university_goal(client)

    with pytest.raises(planning.PlanInvalidError) as refused:
        await planning.propose_version(db_session, schoolgirl, strategy=planning.Strategy.COMBINED)
    draft = await planning.build_draft(db_session, schoolgirl, strategy=planning.Strategy.COMBINED)
    fixed = await planning.build_draft(db_session, schoolgirl, strategy=planning.Strategy.COMBINED, hours_per_week=14)

    assert {e.code for e in refused.value.errors} == {planning.PlanErrorCode.WEEK_OVERLOAD}
    assert draft.errors == refused.value.errors
    assert (fixed.errors, len(fixed.steps)) == ((), 8)
    assert all(step.step_id is None for step in fixed.steps)
    assert await versions(client) == {}


async def test_accepted_plan_is_read_through_the_interface(
    client: Client, schoolgirl: uuid.UUID, db_session: AsyncSession
) -> None:
    _, steps = await accepted_plan(client, db_session, "olympiads")
    goal = await planning.get_active_goal(db_session, schoolgirl)
    assert goal is not None

    plan = await planning.get_accepted_version(db_session, schoolgirl)

    assert plan is not None
    assert (plan.number, plan.strategy, plan.status) == (
        1, planning.Strategy.OLYMPIADS, planning.PlanVersionStatus.ACCEPTED,
    )  # fmt: skip
    assert {s.title for s in plan.steps} == set(steps)
    final = next(s for s in plan.steps if s.title == "olymp_vp_final")
    assert len(final.serves_variant_ids) == 2  # a shared node: two programs of two universities
    assert {(e.from_step_id, e.to_step_id, e.reason.value) for e in plan.edges} >= {
        (uuid.UUID(steps["olymp_vp_qualifying"]["id"]), final.id, "next_stage")
    }
