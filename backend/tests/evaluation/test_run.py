"""A small run end to end: real application, real database, records, metrics and the report."""

from datetime import UTC, datetime

from evaluation import metrics, report, runner
from evaluation.dataset import CatalogMode, load_events, load_people

PEOPLE = ("school-10-moscow-two-universities", "school-11-samara-three-hours")
EVENTS = ("user-step-failed", "staff-rule-changed-by-hand")


async def test_run_builds_routes_plays_events_and_reports_what_it_measured() -> None:
    people = [person for person in load_people() if person.id in PEOPLE]
    events = [event for event in load_events() if event.id in EVENTS]
    assert len(people) == len(PEOPLE)
    assert len(events) == len(EVENTS)

    result = await runner.run(CatalogMode.VERIFIED, people, events)
    summary = metrics.summarize(result)

    builds = {build.person_id: build for build in result.builds}
    assert builds["school-10-moscow-two-universities"].versions
    assert builds["school-10-moscow-two-universities"].seconds_to_first_plan > 0
    assert builds["school-11-samara-three-hours"].versions[0].hours_unknown, "the verified catalog has no hours"
    assert summary.build.people_with_route == len(PEOPLE)
    assert summary.build.routes_with_unknown_hours >= 1
    assert summary.build.feasible.total > 0
    assert summary.build.feasible.hit == summary.build.feasible.total

    played = [record for record in result.events if record.applicable]
    assert {record.event_id for record in played} == set(EVENTS)
    failed_step = next(
        r for r in played if r.event_id == "user-step-failed" and r.person_id == "school-10-moscow-two-universities"
    )
    assert failed_step.outcome == "proposed"
    assert failed_step.done_before >= 1
    assert failed_step.done_kept == failed_step.done_before
    assert summary.preserved_progress.total >= 1
    assert summary.replan_success.total == len(played)

    not_measured = [report.NotMeasured("Сравнение с «голой» моделью", "Нет ключа.")]
    now = datetime(2026, 12, 11, 3, 0, tzinfo=UTC)
    text = report.render_markdown([summary], not_measured=not_measured, generated_at=now)
    assert "## Пять метрик" in text
    assert str(summary.build.feasible) in text
    assert "Нет ключа." in text
    assert report.render_json([result], [summary], not_measured=not_measured, generated_at=now).startswith("{")
