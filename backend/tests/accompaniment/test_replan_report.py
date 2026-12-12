"""How one rebuild is reported for the "replanning success" metric."""

import uuid

from tnavigator.modules.accompaniment.domain.impact import ChangeOutcome, FailureKind, replan_report

DONE = uuid.uuid4()
OTHER = uuid.uuid4()


def test_new_version_that_keeps_finished_steps_is_a_success() -> None:
    report = replan_report(ChangeOutcome.PROPOSED, None, done_before=[DONE], steps_after=[DONE, OTHER])

    assert (report["changed"], report["validation_passed"], report["progress_kept"], report["success"]) == (
        True, True, True, True,
    )  # fmt: skip


def test_new_version_that_lost_a_finished_step_is_not_a_success() -> None:
    report = replan_report(ChangeOutcome.AUTO_APPLIED, None, done_before=[DONE], steps_after=[OTHER])

    assert (report["validation_passed"], report["progress_kept"], report["success"]) == (True, False, False)


def test_no_change_keeps_the_accepted_plan_and_counts_as_handled() -> None:
    report = replan_report(ChangeOutcome.NO_CHANGE, None, done_before=[DONE], steps_after=None)

    assert (report["changed"], report["progress_kept"], report["success"]) == (False, True, True)


def test_failed_rebuild_is_never_a_success() -> None:
    for failure in FailureKind:
        report = replan_report(ChangeOutcome.FAILED, failure, done_before=[], steps_after=None)

        assert (report["failure"], report["validation_passed"], report["success"]) == (failure.value, False, False)
