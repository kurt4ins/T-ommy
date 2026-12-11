"""Plays the evaluation set against the application and records what happened, run by run.

Two passes over each catalog:

* building: every person registers, fills in the profile, sets the goal and asks for routes;
* events: for every event the world is built again, people accept a route and make some progress,
  the event happens, the worker processes it, and the result is measured for every person it touched.

Nothing is filtered out: a person who got no route and an event whose rebuild failed are records too.
"""

import time
import uuid
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Any

from litestar.testing import AsyncTestClient
from sqlalchemy import select, update

from evaluation import world
from evaluation.checks import (
    OpportunityFacts,
    PersonFacts,
    SkillGrant,
    StepVerdict,
    check_plan,
    named_skill_gaps,
    step_from_api,
)
from evaluation.dataset import CatalogMode, EventSpec, PersonSpec, fits
from evaluation.world import CatalogIndex, Person, WorldError
from tnavigator.app import create_app
from tnavigator.db import session_scope
from tnavigator.modules.accompaniment import interface as accompaniment
from tnavigator.modules.accompaniment.application import reminders
from tnavigator.modules.accompaniment.domain.impact import REPLAN_NOTES_KEY
from tnavigator.modules.accompaniment.infrastructure.models import EventImpactModel, EventModel
from tnavigator.modules.catalog import interface as catalog
from tnavigator.modules.catalog.infrastructure.models import OpportunityModel, ProgramExamRequirementModel
from tnavigator.modules.planning import interface as planning
from tnavigator.modules.profile import interface as profile

OUTCOME_ORDER = ("failed", "proposed", "auto_applied", "no_change")
"""When one action records several events, the strongest outcome describes the action."""
NOT_TOUCHED = "not_touched"
GOAL_KINDS = ("internship",)
"""Steps that are the goal itself: a person does not "finish" them to make progress."""
SELECTION_KINDS = ("exam", "olympiad")


@dataclass(frozen=True, slots=True)
class VersionRecord:
    strategy: str
    feasibility: str
    open_steps: int
    feasible_steps: int
    problems: dict[str, int]
    validator_errors: tuple[str, ...]
    shared_step_share: float
    hours_unknown: int
    uncovered: int
    conditional_steps: int = 0
    """Steps that lack only a skill the version itself names as a gap."""


@dataclass(frozen=True, slots=True)
class BuildRecord:
    person_id: str
    track: str
    goal_type: str
    variants: int
    seconds_to_first_plan: float
    requests: int
    versions: tuple[VersionRecord, ...]
    skipped: tuple[tuple[str, str], ...]
    """(strategy, reason) of the routes that were not shown."""
    error: str | None = None


@dataclass(frozen=True, slots=True)
class EventRecord:
    event_id: str
    source: str
    person_id: str
    applicable: bool
    note: str = ""
    outcome: str = NOT_TOUCHED
    """``failed``, ``proposed``, ``auto_applied``, ``no_change`` or ``not_touched``."""
    event_types: tuple[str, ...] = ()
    accept_status: int | None = None
    """HTTP status of accepting the proposed version, when there was one."""
    validator_errors: tuple[str, ...] = ()
    open_steps: int = 0
    feasible_steps: int = 0
    conditional_steps: int = 0
    overload_choice: bool = False
    """The plan no longer fitted the week: the service proposed a lighter version and named the other ways out."""
    problems: dict[str, int] = field(default_factory=dict)
    done_before: int = 0
    done_kept: int = 0
    done_useful: int = 0
    """Finished steps that are still in the plan and still serve at least one variant of the goal."""
    success: bool = False


@dataclass(frozen=True, slots=True)
class RunResult:
    mode: CatalogMode
    people: int
    builds: tuple[BuildRecord, ...]
    events: tuple[EventRecord, ...]


# --- facts for the independent check ----------------------------------------------------------------------


def _grade_bounds(value: Mapping[str, Any] | None) -> tuple[int | None, int | None] | None:
    low, high = (value or {}).get("min"), (value or {}).get("max")
    if (low is None and high is None) or not all(isinstance(v, int | None) for v in (low, high)):
        return None
    return low, high


def opportunity_facts(record: catalog.Opportunity) -> OpportunityFacts:
    skills, grade, unreadable = [], None, 0
    for requirement in record.requirements:
        if requirement.type is catalog.RequirementType.SKILL and requirement.skill_code and requirement.min_level:
            skills.append(SkillGrant(requirement.skill_code, requirement.min_level))
        elif requirement.type is catalog.RequirementType.GRADE and _grade_bounds(requirement.value):
            grade = _grade_bounds(requirement.value)
        else:
            unreadable += 1
    return OpportunityFacts(
        id=record.id,
        title=record.title,
        kind=record.kind.value,
        published=record.status is catalog.OpportunityStatus.PUBLISHED,
        audience_track=record.audience_track,
        grade_min=record.grade_min,
        grade_max=record.grade_max,
        format=record.format,
        price=record.price,
        starts_on=record.starts_on,
        deadline_on=record.deadline_on,
        ends_on=record.ends_on,
        skill_requirements=tuple(skills),
        grade_requirement=grade,
        unreadable_requirements=unreadable,
        gives_skills=tuple(
            SkillGrant(o.skill_code, o.level)
            for o in record.outcomes
            if o.type is catalog.OutcomeType.SKILL and o.skill_code and o.level
        ),
        next_stage_ids=tuple(o.next_opportunity_id for o in record.outcomes if o.next_opportunity_id),
    )


async def read_opportunities() -> dict[uuid.UUID, OpportunityFacts]:
    async with session_scope() as session:
        found = await catalog.search_opportunities(
            session, catalog.OpportunityFilter(statuses=tuple(catalog.OpportunityStatus)), limit=1000
        )
    return {record.id: opportunity_facts(record) for record in found}


async def read_person(user_id: uuid.UUID) -> PersonFacts:
    async with session_scope() as session:
        answers = await profile.get_profile(session, user_id)
        skills = await profile.get_skill_levels(session, user_id)
    if answers is None:
        raise WorldError(f"User {user_id} has no profile")
    return PersonFacts(
        track=answers.track.value,
        grade=answers.grade,
        hours_per_week=answers.hours_per_week,
        paid_prep=answers.paid_prep,
        format=answers.format.value,
        skills=skills,
    )


def problem_counts(verdicts: Sequence[StepVerdict]) -> dict[str, int]:
    return dict(sorted(Counter(problem.value for verdict in verdicts for problem in verdict.problems).items()))


async def judge(version: Mapping[str, Any], user_id: uuid.UUID, today: date) -> list[StepVerdict]:
    """The independent verdict on every open step of a version as the API returned it."""
    return check_plan(
        [step_from_api(step) for step in version["steps"]],
        opportunities=await read_opportunities(),
        person=await read_person(user_id),
        today=today,
        named_gaps=named_skill_gaps(version.get("metrics")),
    )


async def validator_errors(version_id: str) -> tuple[str, ...]:
    """What the service's own validator says about a stored version right now."""
    async with session_scope() as session:
        errors = await planning.validate_version(session, uuid.UUID(version_id))
    return tuple(sorted(error.code.value for error in errors))


# --- building -----------------------------------------------------------------------------------------------


async def _version_record(version: Mapping[str, Any], user_id: uuid.UUID, today: date) -> VersionRecord:
    verdicts = await judge(version, user_id, today)
    metrics = version["metrics"] or {}
    return VersionRecord(
        strategy=version["strategy"],
        feasibility=version["feasibility"],
        open_steps=len(verdicts),
        feasible_steps=sum(v.feasible for v in verdicts),
        conditional_steps=sum(v.conditional for v in verdicts),
        problems=problem_counts(verdicts),
        validator_errors=await validator_errors(version["id"]),
        shared_step_share=float(metrics.get("shared_step_share", 0.0)),
        hours_unknown=len(metrics.get("hours_unknown", [])),
        uncovered=len(metrics.get("uncovered", [])),
    )


async def first_routes(person: Person) -> tuple[dict[str, Any], dict[str, Any]]:
    """A person goes from the first screen to routes: registration, profile, goal, proposals."""
    await person.onboard()
    goal = await person.set_goal()
    return goal, await person.propose()


async def build_for(person: Person, today: date) -> BuildRecord:
    """The way to the first routes, timed, with an independent verdict on every route shown."""
    spec = person.spec
    started = time.perf_counter()
    try:
        goal, proposals = await first_routes(person)
    except WorldError as error:
        return BuildRecord(spec.id, spec.track, spec.goal.type, 0, 0.0, 0, (), (), error=str(error))
    elapsed = time.perf_counter() - started
    requests = person.requests
    versions = [await _version_record(v, person.user_id, today) for v in proposals["versions"]]
    return BuildRecord(
        person_id=spec.id,
        track=spec.track,
        goal_type=spec.goal.type,
        variants=len(goal["variants"]),
        seconds_to_first_plan=round(elapsed, 3),
        requests=requests,
        versions=tuple(versions),
        skipped=tuple((s["strategy"], s["reason"]) for s in proposals["skipped"]),
    )


def pick_route(proposals: Mapping[str, Any], preferred: str | None = None) -> dict[str, Any] | None:
    """Which of the offered routes the person takes: the one they prefer, otherwise the last (the fullest) one."""
    versions: list[dict[str, Any]] = proposals["versions"]
    for version in versions:
        if version["strategy"] == preferred:
            return version
    return versions[-1] if versions else None


# --- events -------------------------------------------------------------------------------------------------


def _open_steps(version: Mapping[str, Any]) -> list[dict[str, Any]]:
    steps: list[dict[str, Any]] = [s for s in version["steps"] if s["status"] in ("planned", "in_progress")]
    return sorted(steps, key=lambda s: (s["week_start"], s["title"]))


async def make_progress(person: Person, count: int) -> list[str]:
    """The person finishes the first steps of the accepted plan. Returns the ids of the finished steps."""
    accepted = (await person.plan())["accepted"]
    workable = [s for s in _open_steps(accepted) if s["kind"] not in GOAL_KINDS]
    # Courses and preparation first: finishing a selection round "somehow" would hide what the event does.
    workable.sort(key=lambda s: (s["kind"] in SELECTION_KINDS, s["week_start"], s["title"]))
    done = []
    for step in workable[:count]:
        await person.mark_step(step["id"], "done", feedback="ok")
        done.append(step["id"])
    return done


async def _set_fields(model: Any, row_id: uuid.UUID, values: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    """Edits a catalog row the way a fresh crawl would have published it. Returns ``{field: {old, new}}``."""
    async with session_scope() as session:
        row = await session.get_one(model, row_id)
        changes = {}
        for name, raw in values.items():
            new = date.fromisoformat(raw) if name.endswith("_on") and isinstance(raw, str) else raw
            changes[name] = {"old": _plain(getattr(row, name)), "new": _plain(new)}
            setattr(row, name, new)
    return changes


def _plain(value: Any) -> Any:
    return value.isoformat() if isinstance(value, date) else value


async def change_opportunity(index: CatalogIndex, event: EventSpec) -> None:
    """The crawler published a changed record: the row changes and the catalog's event is recorded."""
    opportunity_id = index.opportunity(event.params["opportunity"])
    changes = await _set_fields(OpportunityModel, opportunity_id, event.params["set"])
    async with session_scope() as session:
        (record,) = await catalog.get_opportunities(session, [opportunity_id])
        await accompaniment.record_event(
            session,
            type=event.params["type"],
            origin=accompaniment.EventOrigin.CRAWLER,
            opportunity_id=opportunity_id,
            payload={
                "title": record.title,
                "url": record.url,
                "changes": changes,
                "program_ids": [str(o.program_id) for o in record.outcomes if o.program_id],
            },
        )


async def change_program_rule(index: CatalogIndex, event: EventSpec) -> None:
    """A university raised the minimum score of a subject: the catalog reports changed rules of the program."""
    organization, name = event.params["program"]
    program_id = index.program(organization, name)
    async with session_scope() as session:
        await session.execute(
            update(ProgramExamRequirementModel)
            .where(
                ProgramExamRequirementModel.program_id == program_id,
                ProgramExamRequirementModel.subject == event.params["subject"],
            )
            .values(min_score=event.params["min_score"])
        )
        await accompaniment.record_event(
            session,
            type=accompaniment.EventType.RULE_CHANGED,
            origin=accompaniment.EventOrigin.CRAWLER,
            program_id=program_id,
            payload={"title": f"{organization}: {name}", "changes": {"min_score": {"new": event.params["min_score"]}}},
        )


@dataclass(slots=True)
class Acted:
    """What a person-level action did. ``today`` is set when the action moved the calendar."""

    applicable: bool
    note: str = ""
    today: date | None = None


async def _fail_step(person: Person, event: EventSpec, accepted: Mapping[str, Any]) -> Acted:
    steps = [s for s in _open_steps(accepted) if s["kind"] not in GOAL_KINDS]
    preferred = [s for s in steps if s["kind"] in event.params.get("prefer_kinds", SELECTION_KINDS)]
    if not steps:
        return Acted(False, "no open step to fail")
    step = (preferred or steps)[0]
    await person.mark_step(step["id"], "failed")
    return Acted(True, step["title"])


async def _change_hours(person: Person, event: EventSpec, accepted: Mapping[str, Any]) -> Acted:
    current = (await person.call("GET", "/api/profile"))["hours_per_week"]
    new = max(1, round(current * event.params["factor"]) + event.params.get("add", 0))
    if new == current:
        return Acted(False, "hours would not change")
    await person.call("PATCH", "/api/profile", json={"hours_per_week": new})
    return Acted(True, f"{current} → {new} ч")


async def _remove_variant(person: Person, event: EventSpec, accepted: Mapping[str, Any]) -> Acted:
    goal = await person.call("GET", "/api/planning/goal")
    if len(goal["variants"]) < 2:  # noqa: PLR2004
        return Acted(False, "the goal has a single variant")
    last = max(goal["variants"], key=lambda v: v["priority"])
    await person.call("DELETE", f"/api/planning/goal/variants/{last['id']}")
    return Acted(True, last["label"])


async def _add_variant(person: Person, event: EventSpec, accepted: Mapping[str, Any]) -> Acted:
    goal = await person.call("GET", "/api/planning/goal")
    if goal["type"] != "university":
        return Acted(False, "not a university goal")
    program_id = str(person.index.program(*event.params["program"]))
    if any(v["program_id"] == program_id for v in goal["variants"]):
        return Acted(False, "the program is already in the goal")
    status, body = await person.try_call("POST", "/api/planning/goal/variants", json={"program_id": program_id})
    if status != 201:  # noqa: PLR2004
        return Acted(False, f"the goal does not take the program: {(body or {}).get('code')}")
    return Acted(True, " · ".join(event.params["program"]))


async def _report_scores(person: Person, event: EventSpec, accepted: Mapping[str, Any]) -> Acted:
    if person.spec.track != "school":
        return Acted(False, "exam scores are for school students")
    for subject, score in event.params["scores"].items():
        await person.call(
            "POST", "/api/profile/exam-scores", json={"subject": subject, "score": score, "kind": event.params["kind"]}
        )
    return Acted(True, ", ".join(f"{s} {v}" for s, v in event.params["scores"].items()))


async def _miss_deadline(person: Person, event: EventSpec, accepted: Mapping[str, Any]) -> Acted:
    dated = [s for s in _open_steps(accepted) if s["deadline_on"] and s["kind"] not in GOAL_KINDS]
    if not dated:
        return Acted(False, "no open step with a deadline")
    step = min(dated, key=lambda s: (s["deadline_on"], s["title"]))
    day = date.fromisoformat(step["deadline_on"]) + timedelta(days=event.params.get("days_after", 3))
    world.set_today(day)
    async with session_scope() as session:
        reported = await reminders.report_missed_deadlines(
            session, person.user_id, datetime(day.year, day.month, day.day, 12, 0, tzinfo=UTC)
        )
    return Acted(reported > 0, f"{step['title']} ({step['deadline_on']})", today=day)


async def _staff_event(person: Person, event: EventSpec, accepted: Mapping[str, Any]) -> Acted:
    """The hidden demo button: a staff member records an event about this person by hand."""
    await world.make_staff(person.user_id)
    step = next((s for s in _open_steps(accepted) if s["opportunity_id"]), None)
    body = {
        "type": event.params["type"],
        "user_id": str(person.user_id),
        "opportunity_id": step["opportunity_id"] if step else None,
        "payload": {"summary": event.params["summary"]},
    }
    await person.call("POST", "/api/accompaniment/events", json=body)
    return Acted(True, event.params["summary"])


PERSON_ACTIONS = {
    "fail_step": _fail_step,
    "change_hours": _change_hours,
    "remove_variant": _remove_variant,
    "add_variant": _add_variant,
    "report_scores": _report_scores,
    "miss_deadline": _miss_deadline,
    "staff_event": _staff_event,
}
CATALOG_ACTIONS = {"change_opportunity": change_opportunity, "change_program_rule": change_program_rule}


async def _impacts_since(plan_id: uuid.UUID, known: set[uuid.UUID]) -> list[tuple[str, str]]:
    """(event type, outcome) of the events that touched the plan after the baseline."""
    async with session_scope() as session:
        rows = await session.execute(
            select(EventImpactModel, EventModel)
            .join(EventModel, EventModel.id == EventImpactModel.event_id)
            .where(EventImpactModel.plan_id == plan_id)
            .order_by(EventModel.created_at)
        )
        found = []
        for impact, event in rows.all():
            if event.id in known:
                continue
            notes = event.payload.get(REPLAN_NOTES_KEY) or {}
            found.append((event.type, "failed" if str(plan_id) in notes else impact.resolution))
    return found


async def _known_events() -> set[uuid.UUID]:
    async with session_scope() as session:
        return set(await session.scalars(select(EventModel.id)))


async def measure(
    person: Person,
    event: EventSpec,
    *,
    plan_id: uuid.UUID,
    known_events: set[uuid.UUID],
    done: Sequence[str],
    today: date,
    note: str,
) -> EventRecord:
    """What the event did to one person's plan, and whether the result is a plan they can go on with."""
    impacts = await _impacts_since(plan_id, known_events)
    outcomes = [outcome for _, outcome in impacts]
    outcome = next((o for o in OUTCOME_ORDER if o in outcomes), NOT_TOUCHED)
    plan = await person.plan()
    accept_status = None
    overload_choice = False
    if outcome == "proposed":
        # The person agrees with the rebuild; the newest proposal is the one built on the latest state.
        newest = max(plan["proposed"], key=lambda v: v["number"])
        overload_choice = bool((newest["metrics"] or {}).get("overload"))
        accept_status, _ = await person.accept(newest, plan["accepted"]["number"])
        plan = await person.plan()
    final = plan["accepted"]
    verdicts = await judge(final, person.user_id, today)
    errors = await validator_errors(final["id"])
    kept = {s["id"]: s for s in final["steps"] if s["status"] == "done"}
    done_kept = [step_id for step_id in done if step_id in kept]
    record = EventRecord(
        event_id=event.id,
        source=event.source,
        person_id=person.spec.id,
        applicable=True,
        note=note,
        outcome=outcome,
        event_types=tuple(event_type for event_type, _ in impacts),
        accept_status=accept_status,
        validator_errors=errors,
        open_steps=len(verdicts),
        feasible_steps=sum(v.feasible for v in verdicts),
        conditional_steps=sum(v.conditional for v in verdicts),
        overload_choice=overload_choice,
        problems=problem_counts(verdicts),
        done_before=len(done),
        done_kept=len(done_kept),
        done_useful=sum(1 for step_id in done_kept if kept[step_id]["serves_variant_ids"]),
    )
    success = (
        outcome not in ("failed", NOT_TOUCHED)
        and accept_status in (None, 200)
        and not errors
        and record.feasible_steps + record.conditional_steps == record.open_steps
        and record.done_kept == record.done_before
    )
    return EventRecord(**{**_as_dict(record), "success": success})


def _as_dict(record: EventRecord) -> dict[str, Any]:
    return {name: getattr(record, name) for name in EventRecord.__slots__}


@dataclass(slots=True)
class _Ready:
    person: Person
    plan_id: uuid.UUID
    done: list[str]


async def _settle(person: Person) -> None:
    """The person agrees with whatever their own progress led to, so that the event starts from a settled plan."""
    for _ in range(5):
        plan = await person.plan()
        if not plan["proposed"]:
            return
        newest = max(plan["proposed"], key=lambda v: v["number"])
        status, body = await person.accept(newest, plan["accepted"]["number"])
        if status != 200:  # noqa: PLR2004
            raise WorldError(f"{person.spec.id}: could not settle the plan before the event: {status} {body}")
    raise WorldError(f"{person.spec.id}: proposals keep coming before the event")


async def _prepare(client: Any, specs: Sequence[PersonSpec], index: CatalogIndex, event: EventSpec) -> list[_Ready]:
    """Everybody who can get a route accepts one and makes some progress. People without a route take no part."""
    going: list[tuple[Person, list[str]]] = []
    for spec in specs:
        person = Person(client, spec, index)
        _, proposals = await first_routes(person)
        route = pick_route(proposals, spec.prefers)
        if route is None:
            continue
        await person.accept(route, None)
        going.append((person, await make_progress(person, event.done_before)))
    await world.drain_events()
    ready = []
    for person, done in going:
        await _settle(person)
        accepted = (await person.plan())["accepted"]
        async with session_scope() as session:
            version = await planning.get_version(session, uuid.UUID(accepted["id"]))
        if version is None:
            raise WorldError(f"{person.spec.id}: the accepted version disappeared")
        ready.append(_Ready(person, version.plan_id, done))
    return ready


async def play_event(
    client: Any, specs: Sequence[PersonSpec], mode: CatalogMode, event: EventSpec
) -> list[EventRecord]:
    """One event in a freshly built world. Returns a record for every person with a plan."""
    await world.reset_database()
    world.set_today(world.TODAY)
    index = await world.load_catalog(mode)
    ready = await _prepare(client, specs, index, event)
    records = []
    if event.action in CATALOG_ACTIONS:
        known = await _known_events()
        await CATALOG_ACTIONS[event.action](index, event)
        await world.drain_events()
        for one in ready:
            record = await measure(
                one.person, event, plan_id=one.plan_id, known_events=known, done=one.done, today=world.TODAY, note=""
            )
            if record.outcome == NOT_TOUCHED:
                # The plan does not use the changed record: the event is not about this person.
                record = EventRecord(event.id, event.source, one.person.spec.id, applicable=False, note="not affected")
            records.append(record)
        return records
    for one in ready:
        world.set_today(world.TODAY)
        known = await _known_events()
        accepted = (await one.person.plan())["accepted"]
        acted = await PERSON_ACTIONS[event.action](one.person, event, accepted)
        if not acted.applicable:
            records.append(EventRecord(event.id, event.source, one.person.spec.id, applicable=False, note=acted.note))
            continue
        await world.drain_events()
        records.append(
            await measure(
                one.person,
                event,
                plan_id=one.plan_id,
                known_events=known,
                done=one.done,
                today=acted.today or world.TODAY,
                note=acted.note,
            )
        )
    world.set_today(world.TODAY)
    return records


async def run(
    mode: CatalogMode, people: Sequence[PersonSpec], events: Sequence[EventSpec], *, progress: Any = None
) -> RunResult:
    """Both passes over one catalog. ``progress`` is called with a line of text after every stage."""
    say = progress or (lambda _: None)
    specs = [spec for spec in people if fits(spec.catalog, mode)]
    builds: list[BuildRecord] = []
    records: list[EventRecord] = []
    async with AsyncTestClient(app=create_app()) as client:
        with world.frozen_today(world.TODAY):
            await world.reset_database()
            index = await world.load_catalog(mode)
            for spec in specs:
                builds.append(await build_for(Person(client, spec, index), world.TODAY))
            say(f"{mode.value}: routes built for {len(specs)} people")
            for event in events:
                if not fits(event.catalog, mode):
                    continue
                found = await play_event(client, specs, mode, event)
                records += found
                say(f"{mode.value}: event {event.id}: {Counter(r.outcome for r in found if r.applicable)}")
            await world.reset_database()
    return RunResult(mode, len(specs), tuple(builds), tuple(records))
