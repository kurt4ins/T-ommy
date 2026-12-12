"""What a rebuild tells product analytics: every request and how it ended, once the rebuild is committed."""

import uuid
from typing import Any

import pytest
from sqlalchemy import update
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncSession

from tests.conftest import RecordedAnalytics
from tests.planning.conftest import Client, Neighbours
from tests.replanning.conftest import accepted_plan, mark, process, process_pending
from tests.replanning.test_orchestration import NOW, moved_course, record
from tnavigator.db import session_scope
from tnavigator.modules.accompaniment.application import events
from tnavigator.modules.planning import interface as planning
from tnavigator.modules.planning.infrastructure.models import StepModel


def finished(analytics_events: RecordedAnalytics) -> list[dict[str, Any]]:
    return analytics_events.named("replan_finished")


async def test_moved_deadline_is_a_successful_rebuild(
    client: Client,
    schoolgirl: uuid.UUID,
    neighbours: Neighbours,
    db_session: AsyncSession,
    analytics_events: RecordedAnalytics,
) -> None:
    await accepted_plan(client, db_session)
    event_id = await moved_course(neighbours, db_session)

    await process(event_id)

    assert analytics_events.named("replan_requested") == [{"event_type": "deadline_moved", "event_origin": "crawler"}]
    (report,) = finished(analytics_events)
    assert {k: v for k, v in report.items() if k != "duration_ms"} == {
        "event_type": "deadline_moved",
        "event_origin": "crawler",
        "outcome": "auto_applied",
        "failure": None,
        "changed": True,
        "validation_passed": True,
        "progress_kept": True,
        "done_steps_before": 0,
        "success": True,
        "error_codes": [],
    }
    assert report["duration_ms"] >= 0
    assert {distinct_id for _, distinct_id, _ in analytics_events.sent} == {str(schoolgirl)}


async def test_rebuild_after_a_failed_step_keeps_what_is_done(
    client: Client, schoolgirl: uuid.UUID, db_session: AsyncSession, analytics_events: RecordedAnalytics
) -> None:
    _, steps = await accepted_plan(client, db_session, "olympiads")
    await mark(client, steps["course_algorithms"], "done")
    await process_pending(db_session)
    await mark(client, steps["olymp_vp_qualifying"], "failed")

    await process_pending(db_session)

    last = finished(analytics_events)[-1]
    assert (last["event_type"], last["outcome"], last["done_steps_before"]) == ("step_result", "proposed", 1)
    assert (last["progress_kept"], last["success"]) == (True, True)


async def test_rebuild_that_does_not_pass_the_check_is_a_failure_with_its_reasons(
    client: Client,
    schoolgirl: uuid.UUID,
    neighbours: Neighbours,
    db_session: AsyncSession,
    analytics_events: RecordedAnalytics,
) -> None:
    await accepted_plan(client, db_session)
    await db_session.execute(update(StepModel).values(status="in_progress"))
    await db_session.commit()
    event_id = await record(
        neighbours, db_session, type="time_changed", origin="user", user_id=schoolgirl, payload={"hours_per_week": 4}
    )

    await process(event_id)

    (report,) = finished(analytics_events)
    assert (report["outcome"], report["failure"], report["validation_passed"], report["success"]) == (
        "failed", "invalid", False, False,
    )  # fmt: skip
    assert report["error_codes"] == ["week_overload"]
    assert len(analytics_events.named("replan_requested")) == 1


@pytest.mark.usefixtures("schoolgirl")
async def test_rebuild_that_broke_on_the_database_is_counted_once_on_the_retry(
    client: Client,
    neighbours: Neighbours,
    db_session: AsyncSession,
    analytics_events: RecordedAnalytics,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await accepted_plan(client, db_session)
    event_id = await moved_course(neighbours, db_session)
    analytics_events.sent.clear()

    async def unreachable(*_: Any, **__: Any) -> planning.ReplanOutcome:
        raise OperationalError("SELECT 1", {}, ConnectionError("the database went away"))

    with monkeypatch.context() as patched:
        patched.setattr(planning, "replan", unreachable)
        with pytest.raises(OperationalError):
            async with session_scope() as session:
                await events.process_event(session, event_id, NOW)
    assert analytics_events.sent == []

    await process(event_id)
    await process(event_id)  # delivered twice

    assert len(analytics_events.named("replan_requested")) == 1
    assert [r["outcome"] for r in finished(analytics_events)] == ["auto_applied"]
