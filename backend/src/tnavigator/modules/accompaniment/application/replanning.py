"""The rebuild of plans after an event: which plans it touches, what planning makes of them, who is told.

This is the reaction registered with ``register_event_handler``. It runs inside the transaction that
marks the event processed, so everything written here is applied together with that mark or not at all.

For every plan the event touches:

1. planning rebuilds the accepted plan (``planning.replan``): plain code, no model;
2. the result is written to ``event_impacts`` as ``auto_applied``, ``proposed`` or ``no_change``;
3. the person gets a change notice in Telegram, and a proposed version waits for them on the site;
4. the agent is asked to explain the new version in its own words (see ``_ask_agent_to_explain``).
"""

import logging
import time
import uuid
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from tnavigator import analytics
from tnavigator.errors import AppError
from tnavigator.modules.accompaniment.domain import impact as impacts
from tnavigator.modules.accompaniment.domain.events import Event
from tnavigator.modules.accompaniment.domain.impact import ChangeOutcome, FailureKind, Impact
from tnavigator.modules.accompaniment.domain.schedule import Reminder
from tnavigator.modules.accompaniment.domain.values import EventType, ImpactResolution, NotificationKind
from tnavigator.modules.accompaniment.infrastructure import repository
from tnavigator.modules.accompaniment.infrastructure.models import EventImpactModel, EventModel
from tnavigator.modules.agent import interface as agent
from tnavigator.modules.planning import interface as planning
from tnavigator.modules.profile import interface as profile

logger = logging.getLogger(__name__)

MAX_CHANGES_PAGE = 50

_RESOLUTIONS = {
    planning.ReplanResolution.AUTO_APPLIED: ImpactResolution.AUTO_APPLIED,
    planning.ReplanResolution.PROPOSED: ImpactResolution.PROPOSED,
    planning.ReplanResolution.NO_CHANGE: ImpactResolution.NO_CHANGE,
    # The accepted version stays, so for the plan nothing has changed; the event's payload says why.
    planning.ReplanResolution.INVALID: ImpactResolution.NO_CHANGE,
}


@dataclass(frozen=True, slots=True)
class PlanChange:
    """One thing that happened to a person's plan, for the "what changed" list on the site."""

    event: Event
    impact: Impact
    summary: str
    version: planning.PlanVersion | None


@dataclass(frozen=True, slots=True)
class _Rebuilt:
    outcome: ChangeOutcome
    version: planning.PlanVersion | None = None
    is_new: bool = False
    """``False`` when the version is an earlier proposal the event merely points at."""
    failure: FailureKind | None = None
    errors: list[dict[str, Any]] = field(default_factory=list)


def program_ids(event: Event) -> list[uuid.UUID]:
    """The program the event is about plus the ones the catalog lists in ``payload["program_ids"]``."""
    found = [event.program_id] if event.program_id else []
    listed = event.payload.get("program_ids")
    for raw in listed if isinstance(listed, list) else []:
        try:
            found.append(uuid.UUID(str(raw)))
        except ValueError:
            continue
    return found


async def _person(session: AsyncSession, event: Event) -> uuid.UUID | None:
    """Whose event this is: the user it names, or the owner of the step it names."""
    if event.user_id is not None:
        return event.user_id
    step = await planning.get_step(session, event.step_id) if event.step_id else None
    return await planning.get_plan_owner(session, step.plan_id) if step else None


async def affected_plan_ids(session: AsyncSession, event: Event) -> list[uuid.UUID]:
    """Plans the event may change.

    An event about one person (their result, time, goal or missed deadline) touches only that person's
    plan, whatever catalog records it mentions. An event about the catalog touches every plan whose
    accepted version uses the opportunity or one of the programs.
    """
    if event.user_id is not None or event.step_id is not None:
        owner = await _person(session, event)
        version = await planning.get_accepted_version(session, owner) if owner else None
        return [version.plan_id] if version else []
    programs = program_ids(event)
    if event.opportunity_id is None and not programs:
        return []
    return await planning.find_plan_ids_affected_by(
        session,
        opportunity_ids=[event.opportunity_id] if event.opportunity_id else (),
        program_ids=programs,
    )


def _to_impact(row: EventImpactModel, payload: dict[str, Any]) -> Impact:
    return Impact(
        event_id=row.event_id,
        plan_id=row.plan_id,
        resolution=ImpactResolution(row.resolution),
        plan_version_id=row.plan_version_id,
        outcome=impacts.outcome_of(row.resolution, row.plan_id, payload),
    )


async def _waiting_twin(
    session: AsyncSession, owner: uuid.UUID, version: planning.PlanVersion
) -> planning.PlanVersion | None:
    """An earlier rebuild that already offers the person exactly this change and still waits for them.

    A burst of events (a profile edit writes several at once) would otherwise leave a pile of
    identical proposals to click through.
    """
    signature = impacts.proposal_signature(version.diff)
    for other in await planning.list_versions(session, owner, status=planning.PlanVersionStatus.PROPOSED):
        if (
            other.id != version.id
            and other.plan_id == version.plan_id
            and other.trigger_event_id is not None
            and impacts.proposal_signature(other.diff) == signature
        ):
            return other
    return None


async def _ask_agent_to_explain(
    session: AsyncSession, owner: uuid.UUID, version: planning.PlanVersion, event: Event
) -> None:
    """The hook for the agent's explanation of a rebuilt plan.

    Planning has already built, checked and stored the version, with a description made from the diff.
    The agent finds the version by ``trigger_event_id``, checks it and writes its own description and
    explanation; the run starts after this transaction commits. Nothing here depends on it: when the
    agent cannot be started or fails (no model key, for example), the description from the diff stays
    and the event is processed all the same.
    """
    savepoint = await session.begin_nested()
    try:
        await agent.start_run(
            session,
            user_id=owner,
            trigger=agent.RunTrigger.REPLAN,
            goal_id=version.goal_id,
            trigger_event_id=event.id,
        )
    except SQLAlchemyError:
        raise
    except Exception:
        await savepoint.rollback()
        logger.exception("Agent run for event %s was not started; the description from the diff stays", event.id)
    else:
        await savepoint.commit()


async def _note_failure(
    session: AsyncSession, event: Event, plan_id: uuid.UUID, kind: FailureKind, errors: list[dict[str, Any]]
) -> None:
    row = await repository.get_event_row(session, event.id)
    if row is not None:
        row.payload = impacts.with_failure(row.payload, plan_id, kind, errors)
        await session.flush()


async def _rebuild(session: AsyncSession, event: Event, plan_id: uuid.UUID, owner: uuid.UUID) -> _Rebuilt:
    """Rebuilds one plan inside a savepoint, so that a failure leaves nothing of this plan's rebuild behind."""
    url = event.payload.get("url")
    savepoint = await session.begin_nested()
    try:
        result = await planning.replan(
            session,
            plan_id,
            planning.ReplanEvent(
                type=event.type,
                opportunity_id=event.opportunity_id,
                program_id=event.program_id,
                step_id=event.step_id,
                payload=event.payload,
            ),
            trigger_event_id=event.id,
            reason=impacts.replan_reason(event.type, event.payload),
            source_url=url if isinstance(url, str) else None,
        )
        if result.resolution is planning.ReplanResolution.INVALID:
            await savepoint.rollback()
            errors = [
                {
                    "code": error.code.value,
                    "message": error.message,
                    "step_id": str(error.step_key) if error.step_key else None,
                }
                for error in result.errors
            ]
            return _Rebuilt(ChangeOutcome.FAILED, failure=FailureKind.INVALID, errors=errors)
        twin = None
        if result.resolution is planning.ReplanResolution.PROPOSED and result.version is not None:
            twin = await _waiting_twin(session, owner, result.version)
        if twin is not None:
            # The same proposal is already waiting: the person gets one, both events point at it.
            await savepoint.rollback()
            return _Rebuilt(ChangeOutcome.PROPOSED, twin)
        await savepoint.commit()
        return _Rebuilt(
            ChangeOutcome(_RESOLUTIONS[result.resolution].value), result.version, is_new=result.version is not None
        )
    except SQLAlchemyError:
        # Trouble with the database is not this plan's fault: the whole event is retried.
        raise
    except AppError as error:
        # Planning refuses for a reason it can name, for example the person has no profile yet.
        await savepoint.rollback()
        return _Rebuilt(
            ChangeOutcome.FAILED,
            failure=FailureKind.INVALID,
            errors=[{"code": error.code, "message": error.detail, "step_id": None}],
        )
    except Exception:
        # One broken plan must not keep everybody else's plans from being rebuilt.
        await savepoint.rollback()
        logger.exception("Rebuild of plan %s after event %s failed", plan_id, event.id)
        return _Rebuilt(ChangeOutcome.FAILED, failure=FailureKind.ERROR)


async def _store_reported_hours(session: AsyncSession, event: Event) -> None:
    """Writes the hours a person told the agent into the profile, so the rebuild and every later plan use them.

    The agent reports a plain number. The profile form reports ``{"old": ..., "new": ...}`` after it has
    stored the number itself, and that is left alone. The profile writes no second event for this change.
    """
    hours = event.payload.get("hours_per_week")
    if event.type != EventType.TIME_CHANGED or event.user_id is None:
        return
    if not isinstance(hours, int) or isinstance(hours, bool):
        return
    savepoint = await session.begin_nested()
    try:
        await profile.set_hours_per_week(session, event.user_id, hours)
    except AppError as error:
        # No profile yet, or an unrealistic number: the plan is still rebuilt, on what the profile holds.
        await savepoint.rollback()
        logger.warning("Hours from event %s were not stored in the profile: %s", event.id, error.code)
    else:
        await savepoint.commit()


def _report_rebuild(
    session: AsyncSession,
    event: Event,
    owner: uuid.UUID,
    before: planning.PlanVersion | None,
    rebuilt: _Rebuilt,
    *,
    seconds: float,
) -> None:
    """``replan_requested`` and ``replan_finished`` for the "replanning success" metric, sent once this commits.

    Both go out together, so a rebuild that broke the whole transaction is counted on its next attempt.
    """
    context = {"event_type": event.type, "event_origin": event.origin}
    analytics.capture_after_commit(session, owner, analytics.REPLAN_REQUESTED, context)
    done = [s.id for s in before.steps if s.status is planning.StepStatus.DONE] if before else []
    report = impacts.replan_report(
        rebuilt.outcome,
        rebuilt.failure,
        done_before=done,
        steps_after=[s.id for s in rebuilt.version.steps] if rebuilt.version else None,
    )
    error_codes = sorted({str(e["code"]) for e in rebuilt.errors if e.get("code")})
    analytics.capture_after_commit(
        session,
        owner,
        analytics.REPLAN_FINISHED,
        {**context, **report, "error_codes": error_codes, "duration_ms": round(seconds * 1000)},
    )


async def rebuild_affected_plans(session: AsyncSession, event: Event) -> None:
    """The reaction to every event: rebuild the plans it touches and tell their owners.

    Idempotent: a plan the event has already been applied to is skipped, so a repeated delivery
    neither builds a second version nor sends a second notice.
    """
    await _store_reported_hours(session, event)
    for plan_id in await affected_plan_ids(session, event):
        if await repository.get_impact(session, event.id, plan_id) is not None:
            continue
        owner = await planning.get_plan_owner(session, plan_id)
        if owner is None:
            continue
        before = await planning.get_accepted_version(session, owner)
        started = time.monotonic()
        rebuilt = await _rebuild(session, event, plan_id, owner)
        _report_rebuild(session, event, owner, before, rebuilt, seconds=time.monotonic() - started)
        if rebuilt.failure is not None:
            await _note_failure(session, event, plan_id, rebuilt.failure, rebuilt.errors)
        resolution = ImpactResolution.NO_CHANGE if rebuilt.failure else ImpactResolution(rebuilt.outcome.value)
        await repository.add_impact(
            session,
            event_id=event.id,
            plan_id=plan_id,
            resolution=resolution.value,
            plan_version_id=rebuilt.version.id if rebuilt.version else None,
        )
        if rebuilt.outcome is not ChangeOutcome.NO_CHANGE:
            # The notice is unique per person and moment, so the built-in one for changed conditions is not doubled.
            notice = Reminder(kind=NotificationKind.CHANGE, step_id=None, scheduled_at=event.created_at)
            await repository.add_notifications(session, owner, [notice], event_id=event.id)
        if rebuilt.version is not None and rebuilt.is_new:
            await _ask_agent_to_explain(session, owner, rebuilt.version, event)


async def outcome_for_user(session: AsyncSession, event: EventModel, user_id: uuid.UUID) -> ChangeOutcome | None:
    """What the event did to this person's plan, or ``None`` when no rebuild was recorded for them."""
    for row in await repository.list_impacts(session, [event.id]):
        if await planning.get_plan_owner(session, row.plan_id) == user_id:
            return impacts.outcome_of(row.resolution, row.plan_id, event.payload)
    return None


async def list_impacts(session: AsyncSession, events: list[Event]) -> dict[uuid.UUID, list[Impact]]:
    """Impacts of the given events, keyed by event."""
    payloads = {event.id: event.payload for event in events}
    found: dict[uuid.UUID, list[Impact]] = {event.id: [] for event in events}
    for row in await repository.list_impacts(session, list(payloads)):
        found[row.event_id].append(_to_impact(row, payloads[row.event_id]))
    return found


async def list_plan_changes(session: AsyncSession, user_id: uuid.UUID, *, limit: int = 20) -> list[PlanChange]:
    """What has happened to the person's plan lately, newest first, with the version each event led to."""
    accepted = await planning.get_accepted_version(session, user_id)
    if accepted is None:
        return []
    changes: list[PlanChange] = []
    rows = await repository.list_plan_changes(session, accepted.plan_id, limit=min(limit, MAX_CHANGES_PAGE))
    for impact_row, event_row in rows:
        event = repository.to_event(event_row)
        version = (
            await planning.get_version(session, impact_row.plan_version_id) if impact_row.plan_version_id else None
        )
        subject = impacts.event_subject(event.payload)
        if subject is None and event.step_id is not None:
            step = await planning.get_step(session, event.step_id)
            subject = step.title if step else None
        head = impacts.event_head(event.type)
        changes.append(
            PlanChange(
                event=event,
                impact=_to_impact(impact_row, event.payload),
                summary=f"{head}: {subject.rstrip('.')}" if subject else head,
                version=version,
            )
        )
    return changes


__all__ = [
    "PlanChange",
    "affected_plan_ids",
    "list_impacts",
    "list_plan_changes",
    "outcome_for_user",
    "program_ids",
    "rebuild_affected_plans",
]
