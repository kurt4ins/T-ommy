"""What an event did to a plan it touched, and how the rebuild is described when no better words exist."""

import json
import uuid
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from tnavigator.modules.accompaniment.domain.values import EventType, ImpactResolution

REPLAN_NOTES_KEY = "replan"
"""Key in the event's payload under which the rebuild leaves notes about plans it could not rebuild."""


class ChangeOutcome(StrEnum):
    """What the person is told about their plan after an event."""

    PROPOSED = "proposed"
    AUTO_APPLIED = "auto_applied"
    NO_CHANGE = "no_change"
    # The rebuild did not give a plan that passes the check: the accepted version stays.
    FAILED = "failed"


class FailureKind(StrEnum):
    # The rebuilt plan did not pass the check by code.
    INVALID = "invalid"
    # The rebuild itself broke.
    ERROR = "error"


@dataclass(frozen=True, slots=True)
class Impact:
    event_id: uuid.UUID
    plan_id: uuid.UUID
    resolution: ImpactResolution
    plan_version_id: uuid.UUID | None
    outcome: ChangeOutcome
    """The resolution, or ``failed`` when the plan stays only because the rebuild did not work out."""


EVENT_HEADS: Mapping[str, str] = {
    EventType.DEADLINE_MOVED.value: "Сдвинулся срок",
    EventType.RULE_CHANGED.value: "Изменились условия",
    EventType.STEP_RESULT.value: "Записан результат шага",
    EventType.DEADLINE_MISSED.value: "Прошёл срок шага",
    EventType.TIME_CHANGED.value: "Изменилось время, которое у тебя есть в неделю",
    EventType.GOAL_CHANGED.value: "Изменилась цель",
    EventType.PROFILE_CHANGED.value: "Изменилась анкета",
    EventType.ACHIEVEMENT_ADDED.value: "Добавлено достижение",
    EventType.EXAM_SCORE_CHANGED.value: "Изменился балл экзамена",
}
DEFAULT_HEAD = "Есть изменения в плане"


def event_head(event_type: str) -> str:
    return EVENT_HEADS.get(event_type, DEFAULT_HEAD)


def event_subject(payload: Mapping[str, Any]) -> str | None:
    """The producer's own one-line description wins; the catalog sends the title of the changed record."""
    for key in ("summary", "title"):
        text = payload.get(key)
        if isinstance(text, str) and text.strip():
            return text.strip()
    return None


def replan_reason(event_type: str, payload: Mapping[str, Any]) -> str | None:
    """Why the plan is rebuilt, for the new version's description. ``None`` leaves planning's own wording."""
    subject = event_subject(payload)
    return f"{event_head(event_type)}: {subject.rstrip('.')}" if subject else None


def outcome_of(resolution: str, plan_id: uuid.UUID, payload: Mapping[str, Any]) -> ChangeOutcome:
    notes = payload.get(REPLAN_NOTES_KEY)
    if isinstance(notes, Mapping) and str(plan_id) in notes:
        return ChangeOutcome.FAILED
    return ChangeOutcome(resolution)


def with_failure(
    payload: Mapping[str, Any], plan_id: uuid.UUID, kind: FailureKind, errors: Sequence[Mapping[str, Any]] = ()
) -> dict[str, Any]:
    """The payload with a note that this plan could not be rebuilt and why."""
    notes = payload.get(REPLAN_NOTES_KEY)
    merged = dict(notes) if isinstance(notes, Mapping) else {}
    merged[str(plan_id)] = {"outcome": kind.value, "errors": [dict(error) for error in errors]}
    return {**payload, REPLAN_NOTES_KEY: merged}


def proposal_signature(diff: Mapping[str, Any] | None) -> str | None:
    """Two proposals with the same signature offer the person the very same change to the same accepted version."""
    if not diff or not diff.get("changed"):
        return None
    changed = sorted(
        (str(entry.get("step_id")), str(entry.get("kind")), json.dumps(entry.get("to"), sort_keys=True))
        for entry in diff["changed"]
    )
    return json.dumps([diff.get("base_version"), changed])


def replan_report(
    outcome: ChangeOutcome,
    failure: FailureKind | None,
    *,
    done_before: Collection[uuid.UUID],
    steps_after: Collection[uuid.UUID] | None,
) -> dict[str, Any]:
    """How one rebuild went, for the "replanning success" metric (``replan_finished`` in product analytics).

    ``done_before`` are the finished steps of the accepted version before the rebuild, ``steps_after`` the
    steps of the version the rebuild led to (``None`` when the accepted version stays as it was).
    Progress is kept when every finished step is still in the plan. A rebuild succeeded when it gave a plan
    that passed the check (or rightly changed nothing) and kept the progress.
    """
    failed = outcome is ChangeOutcome.FAILED
    kept = steps_after is None or set(done_before) <= set(steps_after)
    return {
        "outcome": outcome.value,
        "failure": failure.value if failure else None,
        "changed": outcome in (ChangeOutcome.PROPOSED, ChangeOutcome.AUTO_APPLIED),
        "validation_passed": not failed,
        "progress_kept": kept,
        "done_steps_before": len(done_before),
        "success": not failed and kept,
    }
