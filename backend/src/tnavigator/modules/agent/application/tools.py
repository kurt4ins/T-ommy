"""The agent's tools: thin wrappers over the public interfaces of profile, catalog and planning.

A tool reads; nothing is stored while the model is thinking. ``propose_strategies``,
``propose_version`` and ``record_news`` check their input at once and remember what to store;
the run writes it in one transaction when every check has passed.
"""

import uuid
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from tnavigator import analytics
from tnavigator.errors import AppError
from tnavigator.modules.agent.application import clock, serialize
from tnavigator.modules.agent.application.ports import ToolSpec
from tnavigator.modules.agent.application.runtime import PendingEvent, PendingProposal, Runtime
from tnavigator.modules.agent.domain.texts import STRATEGY_NAMES
from tnavigator.modules.agent.domain.values import RunTrigger
from tnavigator.modules.catalog import interface as catalog
from tnavigator.modules.planning import interface as planning
from tnavigator.modules.profile import interface as profile

MAX_LIST = 20
KEY_STEPS = 4

DEFAULT_STRATEGIES: dict[planning.GoalType, tuple[planning.Strategy, ...]] = {
    planning.GoalType.UNIVERSITY: (planning.Strategy.EXAMS, planning.Strategy.OLYMPIADS, planning.Strategy.COMBINED),
    planning.GoalType.INTERNSHIP: (planning.Strategy.COMBINED,),
    planning.GoalType.EXPLORATION: (planning.Strategy.CUSTOM,),
}

NEWS_TYPES = ("time_changed", "exam_score_changed", "achievement_added", "profile_changed")


class ToolInputError(Exception):
    """The model called a tool with arguments that cannot be used. The text goes back to the model."""


type Handler = Callable[[Runtime, AsyncSession, dict[str, Any]], Awaitable[dict[str, Any]]]


@dataclass(frozen=True, slots=True)
class Tool:
    spec: ToolSpec
    handler: Handler


# --- arguments ----------------------------------------------------------------------------------------


def _uuid(value: Any, name: str) -> uuid.UUID:
    try:
        return uuid.UUID(str(value))
    except ValueError:
        raise ToolInputError(f"{name}: нужен идентификатор из ответа инструмента, а не «{value}»") from None


def _uuids(args: dict[str, Any], name: str) -> tuple[uuid.UUID, ...]:
    value = args.get(name) or []
    if not isinstance(value, list):
        raise ToolInputError(f"{name}: нужен список идентификаторов")
    return tuple(_uuid(item, name) for item in value)


def _optional_uuids(args: dict[str, Any], name: str) -> tuple[uuid.UUID, ...] | None:
    return _uuids(args, name) if args.get(name) else None


def _int(args: dict[str, Any], name: str) -> int | None:
    value = args.get(name)
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        raise ToolInputError(f"{name}: нужно целое число")
    return value


def _strategy(value: Any) -> planning.Strategy:
    try:
        return planning.Strategy(str(value))
    except ValueError:
        raise ToolInputError(f"strategy: одно из {', '.join(s.value for s in planning.Strategy)}") from None


def _limit(args: dict[str, Any]) -> int:
    return max(1, min(_int(args, "limit") or MAX_LIST, MAX_LIST))


_IDS = {"type": "array", "items": {"type": "string"}}
_NO_ARGS: dict[str, Any] = {"type": "object", "properties": {}}
_STRATEGY = {"type": "string", "enum": [s.value for s in planning.Strategy]}


# --- profile ------------------------------------------------------------------------------------------


async def get_profile(rt: Runtime, session: AsyncSession, _: dict[str, Any]) -> dict[str, Any]:
    snapshot = await profile.get_snapshot(session, rt.user_id)
    liked = [str(i) for i, r in snapshot.feed_reactions.items() if r is profile.Reaction.LIKE]
    disliked = [str(i) for i, r in snapshot.feed_reactions.items() if r is profile.Reaction.DISLIKE]
    return {
        "has_profile": snapshot.profile is not None,
        "profile": serialize.to_json(snapshot.profile),
        "skill_levels": snapshot.skill_levels,
        "exam_scores": serialize.to_json(snapshot.exam_scores),
        "achievements": serialize.to_json(snapshot.achievements),
        "feed_reactions": {"liked": liked, "disliked": disliked, "count": len(liked) + len(disliked)},
    }


# --- catalog ------------------------------------------------------------------------------------------


async def _audience(rt: Runtime, session: AsyncSession) -> profile.Profile | None:
    return await profile.get_profile(session, rt.user_id)


async def search_opportunities(rt: Runtime, session: AsyncSession, args: dict[str, Any]) -> dict[str, Any]:
    try:
        kinds = [catalog.OpportunityKind(str(k)) for k in args.get("kinds") or []]
    except ValueError:
        raise ToolInputError(f"kinds: значения из {', '.join(k.value for k in catalog.OpportunityKind)}") from None
    person = await _audience(rt, session)
    found = await catalog.search_opportunities(
        session,
        catalog.OpportunityFilter(
            kinds=kinds,
            track=person.track.value if person else None,
            grade=person.grade if person else None,
            max_price=_int(args, "max_price"),
            deadline_from=clock.today() if args.get("only_open", True) else None,
            text=str(args["text"]) if args.get("text") else None,
        ),
        limit=_limit(args),
    )
    return {"count": len(found), "opportunities": [serialize.opportunity(o) for o in found]}


async def get_opportunities(_: Runtime, session: AsyncSession, args: dict[str, Any]) -> dict[str, Any]:
    ids = _uuids(args, "ids")[:MAX_LIST]
    found = await catalog.get_opportunities(session, ids)
    return {"count": len(found), "opportunities": [serialize.opportunity(o) for o in found]}


async def get_feed(rt: Runtime, session: AsyncSession, args: dict[str, Any]) -> dict[str, Any]:
    person = await _audience(rt, session)
    reactions = await profile.get_feed_reactions(session, rt.user_id)
    found = await catalog.get_feed(
        session,
        track=person.track.value if person else None,
        grade=person.grade if person else None,
        free_only=bool(person and not person.paid_prep),
        format=person.format.value if person else None,
        exclude_ids=list(reactions),
        today=clock.today(),
        limit=_limit(args),
    )
    return {"count": len(found), "opportunities": [serialize.opportunity(o) for o in found]}


async def search_programs(_: Runtime, session: AsyncSession, args: dict[str, Any]) -> dict[str, Any]:
    organization = _uuid(args["organization_id"], "organization_id") if args.get("organization_id") else None
    found = await catalog.search_programs(
        session, text=str(args["text"]) if args.get("text") else None, organization_id=organization, limit=_limit(args)
    )
    return {"count": len(found), "programs": [serialize.program(p) for p in found]}


async def get_program_details(_: Runtime, session: AsyncSession, args: dict[str, Any]) -> dict[str, Any]:
    program_id = _uuid(args.get("program_id"), "program_id")
    found = await catalog.get_programs(session, [program_id])
    if not found:
        raise ToolInputError("Такой программы нет в каталоге")
    return {
        "program": serialize.program(found[0]),
        "admission_stats": serialize.to_json(await catalog.get_admission_stats(session, program_id)),
        "exam_requirements": serialize.to_json(await catalog.get_exam_requirements(session, program_id)),
    }


async def find_organizations(_: Runtime, session: AsyncSession, args: dict[str, Any]) -> dict[str, Any]:
    name = str(args.get("name") or "").strip()
    if not name:
        raise ToolInputError("name: нужно название")
    found = await catalog.find_organizations(session, name)
    return {
        "count": len(found),
        # Several matches or none: the person is asked, the agent does not guess.
        "ask_the_person": len(found) != 1,
        "organizations": [serialize.to_json(o) for o in found[:MAX_LIST]],
    }


# --- planning: reading --------------------------------------------------------------------------------


async def _variant_labels(session: AsyncSession, goal: planning.Goal) -> dict[uuid.UUID, str]:
    programs = {
        p.id: p for p in await catalog.get_programs(session, [v.program_id for v in goal.variants if v.program_id])
    }
    opportunities = {
        o.id: o
        for o in await catalog.get_opportunities(session, [v.opportunity_id for v in goal.variants if v.opportunity_id])
    }
    labels: dict[uuid.UUID, str] = {}
    for variant in goal.variants:
        if variant.program_id in programs:
            found = programs[variant.program_id]
            labels[variant.id] = f"{found.organization_name} · {found.name}"
        elif variant.opportunity_id in opportunities:
            item = opportunities[variant.opportunity_id]
            labels[variant.id] = f"{item.organization_name} · {item.title}"
    return labels


async def get_goal(rt: Runtime, session: AsyncSession, _: dict[str, Any]) -> dict[str, Any]:
    goal = await planning.get_active_goal(session, rt.user_id)
    if goal is None:
        return {"goal": None}
    labels = await _variant_labels(session, goal)
    data: dict[str, Any] = serialize.to_json(goal)
    data.pop("user_id")
    data["variants"] = [
        {**serialize.to_json(v), "label": labels.get(v.id)}
        for v in goal.variants
        if v.status == planning.VariantStatus.ACTIVE
    ]
    return {"goal": data}


async def get_plan(rt: Runtime, session: AsyncSession, _: dict[str, Any]) -> dict[str, Any]:
    accepted = await planning.get_accepted_version(session, rt.user_id)
    proposed = await planning.list_versions(session, rt.user_id, status=planning.PlanVersionStatus.PROPOSED)
    return {
        "accepted": serialize.version(accepted) if accepted else None,
        "proposed_count": len(proposed),
        "proposed": [serialize.version(v) for v in proposed],
    }


async def _own_version(rt: Runtime, session: AsyncSession, version_id: uuid.UUID) -> planning.PlanVersion:
    found = await planning.get_version(session, version_id)
    if found is None or await planning.get_plan_owner(session, found.plan_id) != rt.user_id:
        raise ToolInputError("Такой версии плана нет")
    return found


async def validate_version(rt: Runtime, session: AsyncSession, args: dict[str, Any]) -> dict[str, Any]:
    found = await _own_version(rt, session, _uuid(args.get("version_id"), "version_id"))
    errors = await planning.validate_version(session, found.id)
    return {"version_id": str(found.id), "valid": not errors, "errors": [serialize.plan_error(e) for e in errors]}


async def get_replan_result(rt: Runtime, session: AsyncSession, _: dict[str, Any]) -> dict[str, Any]:
    """The version the rebuild made for the event this run was started for."""
    event_id = rt.inputs.get("trigger_event_id")
    versions = await planning.list_versions(session, rt.user_id) if event_id else []
    found = next((v for v in reversed(versions) if str(v.trigger_event_id) == event_id), None)
    if found is None:
        return {"version": None}
    rt.replan_version_id = found.id
    return {
        "version": serialize.version(found),
        # Only dates moved: the new version is in force already and the person is told, not asked.
        "applied_automatically": found.status is planning.PlanVersionStatus.ACCEPTED,
    }


async def get_admission(rt: Runtime, session: AsyncSession, _: dict[str, Any]) -> dict[str, Any]:
    variants = await planning.get_admission(session, rt.user_id)
    return {"count": len(variants), "variants": serialize.to_json(variants)}


async def what_if(rt: Runtime, session: AsyncSession, args: dict[str, Any]) -> dict[str, Any]:
    delta = _int(args, "delta")
    if delta is None or not args.get("subject"):
        raise ToolInputError("Нужны subject и delta")
    scenario = await planning.what_if(
        session, rt.user_id, subject=str(args["subject"]), delta=delta, exam_kind=str(args.get("exam_kind") or "ege")
    )
    return {"scenario": serialize.to_json(scenario), "stored": False}


# --- planning: building -------------------------------------------------------------------------------


def _hours(rt: Runtime, args: dict[str, Any]) -> int | None:
    hours = _int(args, "hours_per_week")
    if hours is not None and rt.trigger is not RunTrigger.CHAT:
        # More hours is the person's choice, offered to them and never made for them.
        raise ToolInputError("Часы в неделю меняет только сам человек: предложи ему этот выбор в объяснении")
    return hours


async def _draft(
    rt: Runtime, session: AsyncSession, strategy: planning.Strategy, args: dict[str, Any]
) -> tuple[planning.PlanDraft, PendingProposal]:
    candidates, exclude, hours = (
        _optional_uuids(args, "candidate_opportunity_ids"),
        _uuids(args, "exclude_opportunity_ids"),
        _hours(rt, args),
    )
    built = await planning.build_draft(
        session,
        rt.user_id,
        strategy=strategy,
        candidate_opportunity_ids=candidates,
        exclude_opportunity_ids=exclude,
        hours_per_week=hours,
    )
    return built, PendingProposal(strategy, candidates, exclude, hours, serialize.draft(built))


async def build_draft(rt: Runtime, session: AsyncSession, args: dict[str, Any]) -> dict[str, Any]:
    _, proposal = await _draft(rt, session, _strategy(args.get("strategy")), args)
    return proposal.draft


def _brief(proposal: PendingProposal) -> dict[str, Any]:
    metrics = proposal.draft["metrics"]
    return {
        "strategy": proposal.strategy.value,
        "name": STRATEGY_NAMES[proposal.strategy.value],
        "steps_count": proposal.draft["steps_count"],
        "step_titles": [step["title"] for step in proposal.draft["steps"]],
        **{
            key: metrics.get(key)
            for key in (
                "hours_per_week", "hours_per_week_average", "hours_per_week_capacity", "total_hours", "money",
                "shared_steps", "shared_step_share", "nearest_deadlines", "unconfirmed_facts", "uncovered",
            )
        },
        "steps_with_unknown_hours": len(metrics.get("hours_unknown") or []),
    }  # fmt: skip


def _report_check(rt: Runtime, strategy: planning.Strategy, built: planning.PlanDraft) -> None:
    """Every route the agent proposes goes to the "feasible recommendations" metric, before the filter drops it."""
    check = planning.recommendation_check(built)
    analytics.capture(
        rt.user_id,
        analytics.RECOMMENDATION_VALIDATED,
        {"source": "agent", "trigger": rt.trigger.value, "strategy": strategy.value, **check.properties()},
    )


def _refuse(rt: Runtime, skipped: list[dict[str, Any]]) -> None:
    """Nothing passed the check: the stage ends here, and the graph decides whether a repair is left."""
    rt.invalid = skipped
    rt.stop_stage = True


async def propose_strategies(rt: Runtime, session: AsyncSession, args: dict[str, Any]) -> dict[str, Any]:
    goal = await planning.get_active_goal(session, rt.user_id)
    if goal is None:
        raise planning.GoalNotFoundError
    named = args.get("strategies") or []
    strategies = tuple(_strategy(s) for s in named) or DEFAULT_STRATEGIES[goal.type]
    accepted: list[PendingProposal] = []
    skipped: list[dict[str, Any]] = []
    for strategy in dict.fromkeys(strategies):
        built, proposal = await _draft(rt, session, strategy, args)
        if not built.steps:
            # Why exactly: the olympiads' registration is over, or the catalog has none for the program.
            why = ". ".join(built.metrics.get("benefit_gaps") or ()) or None
            skipped.append(
                {"strategy": strategy.value, "reason": planning.SkipReason.EMPTY.value, "errors": [], "message": why}
            )
            continue
        if any(proposal.signature == other.signature for other in accepted):
            skipped.append({"strategy": strategy.value, "reason": planning.SkipReason.DUPLICATE.value, "errors": []})
            continue
        _report_check(rt, strategy, built)
        if built.errors:
            skipped.append(
                {
                    "strategy": strategy.value,
                    "reason": planning.SkipReason.INVALID.value,
                    "errors": proposal.draft["errors"],
                }
            )
        else:
            accepted.append(proposal)
    if accepted:
        # Like planning does: a new set of routes replaces the one proposed before.
        rt.pending = accepted
        rt.invalid = []
    else:
        _refuse(rt, skipped)
    return {
        "will_be_proposed": [_brief(p) for p in accepted],
        "will_be_proposed_count": len(accepted),
        "skipped": skipped,
    }


async def propose_version(rt: Runtime, session: AsyncSession, args: dict[str, Any]) -> dict[str, Any]:
    strategy = _strategy(args.get("strategy"))
    built, proposal = await _draft(rt, session, strategy, args)
    if built.steps:
        _report_check(rt, strategy, built)
    if built.errors or not built.steps:
        reason = planning.SkipReason.INVALID if built.errors else planning.SkipReason.EMPTY
        _refuse(rt, [{"strategy": strategy.value, "reason": reason.value, "errors": proposal.draft["errors"]}])
        return {"will_be_proposed": False, "reason": reason.value, "errors": proposal.draft["errors"]}
    rt.pending = [p for p in rt.pending if p.strategy is not strategy] + [proposal]
    rt.invalid = []
    return {"will_be_proposed": True, **_brief(proposal)}


async def compare_strategies(rt: Runtime, _: AsyncSession, __: dict[str, Any]) -> dict[str, Any]:
    return {"count": len(rt.pending), "routes": [_brief(p) for p in rt.pending]}


# --- goals to suggest ---------------------------------------------------------------------------------


async def price_of_goal(
    session: AsyncSession,
    user_id: uuid.UUID,
    *,
    goal_type: planning.GoalType,
    program_ids: Sequence[uuid.UUID],
    opportunity_id: uuid.UUID | None,
) -> dict[str, Any]:
    """What the way to a goal costs, counted by the real planner on a goal that is never stored.

    The goal is created inside a savepoint, a route is built for it, and the savepoint is rolled back.
    """
    variants = [planning.NewVariant(program_id=p) for p in program_ids]
    if opportunity_id is not None:
        variants.append(planning.NewVariant(opportunity_id=opportunity_id))
    savepoint = await session.begin_nested()
    try:
        if await planning.get_active_goal(session, user_id) is not None:
            await planning.close_goal(session, user_id)
        await planning.create_goal(session, user_id, type=goal_type, title="Оценка пути", variants=variants)
        strategy = DEFAULT_STRATEGIES[goal_type][-1]
        built = await planning.build_draft(session, user_id, strategy=strategy)
        admission = await planning.get_admission(session, user_id) if goal_type is planning.GoalType.UNIVERSITY else []
    finally:
        await savepoint.rollback()
    steps = sorted(built.steps, key=lambda s: (-s.priority, s.week_start, s.title))
    dated = [s for s in built.steps if s.deadline_on is not None or s.hours_planned > 0]
    admission_years = sorted({a.result.admission_year for a in admission if a.result.admission_year})
    return {
        "feasible": not built.errors and bool(built.steps),
        "errors": [serialize.plan_error(e) for e in built.errors],
        "steps_count": len(built.steps),
        "key_steps": [s.title for s in steps[:KEY_STEPS]],
        "finishes_on": (max(s.week_end for s in dated) + timedelta(days=6)).isoformat() if dated else None,
        "admission_year": admission_years[0] if admission_years else None,
        "hours_per_week": built.metrics.get("hours_per_week"),
        "hours_per_week_capacity": built.metrics.get("hours_per_week_capacity"),
        "total_hours": built.metrics.get("total_hours"),
        "money": built.metrics.get("money"),
        "steps_with_unknown_hours": len(built.metrics.get("hours_unknown") or []),
        "uncovered": serialize.to_json(built.uncovered),
    }


def goal_arguments(args: dict[str, Any]) -> tuple[planning.GoalType, tuple[uuid.UUID, ...], uuid.UUID | None]:
    try:
        goal_type = planning.GoalType(str(args.get("type")))
    except ValueError:
        raise ToolInputError("type: university или internship") from None
    programs = _uuids(args, "program_ids")
    opportunity_id = _uuid(args["opportunity_id"], "opportunity_id") if args.get("opportunity_id") else None
    if goal_type is planning.GoalType.UNIVERSITY and (not programs or opportunity_id):
        raise ToolInputError("Для цели university нужен список program_ids и не нужен opportunity_id")
    if goal_type is planning.GoalType.INTERNSHIP and (programs or not opportunity_id):
        raise ToolInputError("Для цели internship нужен opportunity_id стажировки и не нужны program_ids")
    if goal_type is planning.GoalType.EXPLORATION:
        raise ToolInputError("type: university или internship")
    return goal_type, programs, opportunity_id


async def estimate_goal(rt: Runtime, session: AsyncSession, args: dict[str, Any]) -> dict[str, Any]:
    goal_type, programs, opportunity_id = goal_arguments(args)
    return await price_of_goal(
        session, rt.user_id, goal_type=goal_type, program_ids=programs, opportunity_id=opportunity_id
    )


# --- news of the person -------------------------------------------------------------------------------

_MAX_HOURS = 100
_MAX_SCORE = 100


async def record_news(rt: Runtime, _: AsyncSession, args: dict[str, Any]) -> dict[str, Any]:
    kind = str(args.get("type"))
    if kind not in NEWS_TYPES:
        raise ToolInputError(f"type: одно из {', '.join(NEWS_TYPES)}")
    summary = str(args.get("summary") or "").strip()
    if not summary:
        raise ToolInputError("summary: одна строка о том, что сообщил человек")
    payload: dict[str, Any] = {"summary": summary, "text": rt.inputs.get("message"), "via": "chat"}
    hours, score = _int(args, "hours_per_week"), _int(args, "score")
    if kind == "time_changed":
        if hours is None or not 1 <= hours <= _MAX_HOURS:
            raise ToolInputError("Для time_changed нужно hours_per_week: сколько часов в неделю теперь есть")
        payload["hours_per_week"] = hours
    if kind == "exam_score_changed":
        if score is None or not 0 <= score <= _MAX_SCORE or not args.get("subject"):
            raise ToolInputError("Для exam_score_changed нужны subject и score от 0 до 100")
        payload |= {"subject": str(args["subject"]), "score": score}
    if kind == "achievement_added" and args.get("title"):
        payload["title"] = str(args["title"])
    rt.events.append(PendingEvent(kind, payload))
    return {"will_be_recorded": True, "type": kind, "summary": summary}


# --- the registry -------------------------------------------------------------------------------------


def _tool(name: str, description: str, handler: Handler, parameters: dict[str, Any] | None = None) -> Tool:
    return Tool(ToolSpec(name, description, parameters or _NO_ARGS), handler)


def _object(required: Sequence[str] = (), /, **properties: dict[str, Any]) -> dict[str, Any]:
    return {"type": "object", "properties": properties, "required": list(required)}


_BUILD_ARGS: dict[str, dict[str, Any]] = {
    "candidate_opportunity_ids": {**_IDS, "description": "Из чего собирать. По умолчанию весь каталог"},
    "exclude_opportunity_ids": {**_IDS, "description": "Что не брать в маршрут"},
}
_HOURS = {"type": "integer", "description": "Только если человек сам попросил другие часы в неделю"}

TOOLS: dict[str, Tool] = {
    tool.spec.name: tool
    for tool in (
        _tool("get_profile", "Анкета, навыки, баллы, достижения и реакции в ленте", get_profile),
        _tool("get_goal", "Активная цель и её варианты (программы или стажировки)", get_goal),
        _tool("get_plan", "Принятая версия плана и версии, которые ждут решения", get_plan),
        _tool(
            "search_opportunities",
            "Поиск возможностей в каталоге: олимпиады, курсы, стажировки. Учитывает класс и трек человека",
            search_opportunities,
            _object(
                kinds={
                    "type": "array",
                    "items": {"type": "string", "enum": [k.value for k in catalog.OpportunityKind]},
                },
                text={"type": "string"},
                max_price={"type": "integer"},
                only_open={"type": "boolean", "description": "Только с не прошедшим сроком. По умолчанию да"},
                limit={"type": "integer"},
            ),
        ),
        _tool(
            "get_opportunities",
            "Возможности по идентификаторам: требования, результаты, сроки, часы, цена",
            get_opportunities,
            _object(["ids"], ids=_IDS),
        ),
        _tool(
            "get_feed",
            "Лента: открытые возможности, подходящие анкете, без уже отмеченных",
            get_feed,
            _object(limit={"type": "integer"}),
        ),
        _tool(
            "search_programs",
            "Программы вузов: поиск по названию, коду или вузу",
            search_programs,
            _object(text={"type": "string"}, organization_id={"type": "string"}, limit={"type": "integer"}),
        ),
        _tool(
            "get_program_details",
            "Программа: проходные баллы по годам и экзамены с минимальными баллами",
            get_program_details,
            _object(["program_id"], program_id={"type": "string"}),
        ),
        _tool(
            "find_organizations",
            "Найти вуз или компанию по названию, в том числе разговорному. Несколько совпадений: переспроси человека",
            find_organizations,
            _object(["name"], name={"type": "string"}),
        ),
        _tool("get_admission", "Расчёт поступления: балл человека, проходной прошлого года и разрыв", get_admission),
        _tool(
            "what_if",
            "Сценарий «что если»: сдвинуть балл по предмету шагами по 5. Ничего не сохраняет",
            what_if,
            _object(
                ["subject", "delta"],
                subject={"type": "string"},
                delta={"type": "integer"},
                exam_kind={"type": "string", "enum": ["ege", "internal"]},
            ),
        ),
        _tool(
            "build_draft",
            "Собрать и проверить маршрут, ничего не сохраняя. В errors причины, по которым он не проходит проверку",
            build_draft,
            _object(["strategy"], strategy=_STRATEGY, hours_per_week=_HOURS, **_BUILD_ARGS),
        ),
        _tool(
            "propose_strategies",
            "Предложить маршруты для сравнения. Без strategies берутся все подходящие цели. "
            "Пустой, повторяющий другой или не прошедший проверку маршрут пропускается с причиной",
            propose_strategies,
            _object(strategies={"type": "array", "items": _STRATEGY}, **_BUILD_ARGS),
        ),
        _tool(
            "propose_version",
            "Предложить один маршрут. Если он не проходит проверку, вернутся ошибки, и он не будет предложен",
            propose_version,
            _object(["strategy"], strategy=_STRATEGY, hours_per_week=_HOURS, **_BUILD_ARGS),
        ),
        _tool(
            "validate_version",
            "Проверить сохранённую версию плана по сегодняшнему каталогу и профилю",
            validate_version,
            _object(["version_id"], version_id={"type": "string"}),
        ),
        _tool("compare_strategies", "Числа для сравнения собранных маршрутов", compare_strategies),
        _tool("get_replan_result", "Версия плана после события: что изменилось и что сохранено", get_replan_result),
        _tool(
            "estimate_goal",
            "Цена пути к возможной цели: шаги, часы в неделю, срок. Считает планировщик, ничего не сохраняет",
            estimate_goal,
            _object(
                ["type"],
                type={"type": "string", "enum": ["university", "internship"]},
                program_ids=_IDS,
                opportunity_id={"type": "string"},
            ),
        ),
        _tool(
            "record_news",
            "Записать новость человека о себе как событие. Оно может перестроить план",
            record_news,
            _object(
                ["type", "summary"],
                type={"type": "string", "enum": list(NEWS_TYPES)},
                summary={"type": "string", "description": "Одна строка по-русски"},
                hours_per_week={"type": "integer"},
                subject={"type": "string"},
                score={"type": "integer"},
                title={"type": "string"},
            ),
        ),
    )
}


async def call_tool(rt: Runtime, name: str, args: dict[str, Any]) -> dict[str, Any]:
    """Runs a tool in a short transaction of its own. Raises ``ToolInputError`` or a business error."""
    async with rt.scope() as session:
        return await TOOLS[name].handler(rt, session, args)


def error_text(error: Exception) -> str:
    """What the model is told when a tool could not answer."""
    if isinstance(error, AppError):
        return f"{error.code}: {error.detail}"
    return str(error)
