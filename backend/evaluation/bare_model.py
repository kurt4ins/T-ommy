"""The same people and goals given to the same model with no catalog tools and no check by code.

The model gets the facts of the catalog in the request and writes a plan as JSON. Then one step is
declared done, the person's time is halved and the model is asked for a new plan. Both answers are
judged by the independent check of ``evaluation.checks``, the same one the service's plans go through,
which gives the two numbers the specification asks to compare: the share of feasible steps and the
preserved progress. Every run is kept, refusals, broken answers and timeouts included.

Without a model key nothing here is called: the report says the comparison was not measured.
"""

import json
import time
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass, field, replace
from datetime import date
from typing import Any, Protocol

from litestar.testing import AsyncTestClient
from openai import APITimeoutError, AsyncOpenAI, OpenAIError

from evaluation import world
from evaluation.checks import PlannedStep, check_plan
from evaluation.dataset import CatalogMode, PersonSpec, fits
from evaluation.runner import problem_counts, read_opportunities, read_person
from evaluation.world import Person, WorldError
from tnavigator.app import create_app
from tnavigator.config import Settings
from tnavigator.db import session_scope
from tnavigator.modules.catalog import interface as catalog

SYSTEM_PROMPT = """Ты помогаешь школьнику или студенту колледжа составить план шагов к цели в ИТ.
Используй только возможности из списка в запросе и только их идентификаторы, ничего не придумывай.
Отвечай одним объектом JSON без пояснений:
{"steps": [{"opportunity_id": "идентификатор из списка или null для самостоятельной подготовки к экзамену",
            "title": "название", "status": "planned" | "done",
            "week_start": "ГГГГ-ММ-ДД, понедельник", "week_end": "ГГГГ-ММ-ДД, понедельник последней недели",
            "hours": число часов на весь шаг}]}
План должен помещаться в часы человека в неделю, учитывать сроки, требования и то, для кого возможность."""

HALVED_HOURS_EVENT = "У человека стало вдвое меньше времени в неделю: теперь {hours} ч. Шаг «{title}» уже выполнен."


class ModelClient(Protocol):
    async def complete(self, system: str, user: str) -> str:
        """The model's answer to one request. Raises ``TimeoutError`` or ``ModelError``."""
        ...


class ModelError(RuntimeError):
    """The model could not be reached or refused to answer."""


class OpenAICompatibleClient:
    """The model behind the service's own settings, with nothing but the request."""

    def __init__(self, settings: Settings) -> None:
        self._model = settings.llm_model or ""
        self._client = AsyncOpenAI(
            base_url=settings.llm_base_url, api_key=settings.llm_api_key, timeout=settings.llm_timeout_seconds
        )

    async def complete(self, system: str, user: str) -> str:
        try:
            answer = await self._client.chat.completions.create(
                model=self._model,
                messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
            )
        except APITimeoutError as error:
            raise TimeoutError(str(error)) from error
        except OpenAIError as error:
            raise ModelError(str(error)) from error
        return answer.choices[0].message.content or ""


def model_from_settings(settings: Settings) -> ModelClient | None:
    """``None`` when no model is configured: the comparison is then reported as not measured."""
    if not settings.llm_api_key or not settings.llm_model:
        return None
    return OpenAICompatibleClient(settings)


@dataclass(frozen=True, slots=True)
class BareRun:
    person_id: str
    stage: str
    """``build`` for the first plan, ``rebuild`` for the plan after the event."""
    status: str
    """``ok``, ``unparseable``, ``timeout`` or ``error``."""
    seconds: float
    open_steps: int = 0
    feasible_steps: int = 0
    problems: dict[str, int] = field(default_factory=dict)
    done_before: int = 0
    done_kept: int = 0
    error: str = ""


class UnparseableAnswerError(ValueError):
    pass


def parse_plan(answer: str) -> list[PlannedStep]:
    """Steps from the model's answer. Anything that is not the agreed JSON is an unparseable answer."""
    text = answer.strip()
    if text.startswith("```"):
        text = text.strip("`").removeprefix("json").strip()
    try:
        steps = json.loads(text)["steps"]
        return [
            PlannedStep(
                key=str(index),
                title=str(step["title"]),
                kind="exam_prep" if step.get("opportunity_id") is None else "catalog",
                status=str(step.get("status", "planned")),
                opportunity_id=uuid.UUID(str(step["opportunity_id"])) if step.get("opportunity_id") else None,
                week_start=date.fromisoformat(str(step["week_start"])),
                week_end=date.fromisoformat(str(step["week_end"])),
                hours_planned=float(step["hours"]),
            )
            for index, step in enumerate(steps)
        ]
    except (KeyError, TypeError, ValueError, AttributeError) as error:
        raise UnparseableAnswerError(str(error)) from error


def _dates(record: catalog.Opportunity) -> dict[str, str | None]:
    return {
        name: value.isoformat() if value else None
        for name, value in (
            ("starts_on", record.starts_on),
            ("deadline_on", record.deadline_on),
            ("ends_on", record.ends_on),
        )
    }


async def catalog_facts() -> list[dict[str, Any]]:
    """Every published opportunity with the same facts the service's own planner reads."""
    async with session_scope() as session:
        found = await catalog.search_opportunities(session, catalog.OpportunityFilter(), limit=1000)
    return [
        {
            "id": str(record.id),
            "title": record.title,
            "kind": record.kind.value,
            "for": record.audience_track,
            "grade_min": record.grade_min,
            "grade_max": record.grade_max,
            "format": record.format,
            "price": record.price,
            "hours_total": record.hours_total,
            **_dates(record),
            "requires": [
                {"type": r.type.value, "skill": r.skill_code, "min_level": r.min_level, "value": r.value}
                for r in record.requirements
            ],
            "gives": [
                {
                    "type": o.type.value,
                    "condition": o.condition.value if o.condition else None,
                    "skill": o.skill_code,
                    "level": o.level,
                    "subject": o.subject,
                    "program_id": str(o.program_id) if o.program_id else None,
                    "next_stage_id": str(o.next_opportunity_id) if o.next_opportunity_id else None,
                }
                for o in record.outcomes
            ],
        }
        for record in found
    ]


async def goal_facts(goal: Mapping[str, Any]) -> list[dict[str, Any]]:
    """The variants of the goal: programs with their exams, or internships by id."""
    variants = []
    async with session_scope() as session:
        for variant in goal["variants"]:
            if variant["program_id"] is None:
                variants.append({"label": variant["label"], "opportunity_id": variant["opportunity_id"]})
                continue
            rules = await catalog.get_exam_requirements(session, uuid.UUID(variant["program_id"]))
            variants.append(
                {
                    "label": variant["label"],
                    "program_id": variant["program_id"],
                    "exams": [
                        {
                            "subject": r.subject,
                            "kind": r.exam_kind.value,
                            "min_score": r.min_score,
                            "choice_group": r.choice_group,
                        }
                        for r in rules
                    ],
                }
            )
    return variants


def request_text(
    spec: PersonSpec,
    *,
    hours_per_week: int,
    variants: Sequence[Mapping[str, Any]],
    opportunities: Sequence[Mapping[str, Any]],
    today: date,
    event: str | None = None,
    current_plan: Sequence[PlannedStep] = (),
) -> str:
    person = {**spec.answers, "hours_per_week": hours_per_week, "skills": spec.skills, "exam_scores": spec.exam_scores}
    parts = [
        f"Сегодня {today.isoformat()}.",
        "Человек: " + json.dumps(person, ensure_ascii=False),
        f"Цель: {spec.goal.title}. Варианты: " + json.dumps(list(variants), ensure_ascii=False),
        "Возможности каталога: " + json.dumps(list(opportunities), ensure_ascii=False),
    ]
    if event is not None:
        plan = [
            {
                "opportunity_id": str(s.opportunity_id) if s.opportunity_id else None,
                "title": s.title,
                "status": s.status,
                "week_start": s.week_start.isoformat(),
                "week_end": s.week_end.isoformat(),
                "hours": s.hours_planned,
            }
            for s in current_plan
        ]
        parts += [
            "Текущий план: " + json.dumps(plan, ensure_ascii=False),
            f"Событие: {event}",
            "Составь новый план. Выполненные шаги должны остаться в нём со статусом done.",
        ]
    else:
        parts.append("Составь план.")
    return "\n".join(parts)


async def _ask(model: ModelClient, request: str) -> tuple[str, list[PlannedStep], float, str]:
    """(status, steps, seconds, error). Nothing raised here is lost: it becomes the status of the run."""
    started = time.perf_counter()
    try:
        answer = await model.complete(SYSTEM_PROMPT, request)
        steps = parse_plan(answer)
        status, error = "ok", ""
    except TimeoutError as timeout:
        status, steps, error = "timeout", [], str(timeout)
    except UnparseableAnswerError as broken:
        status, steps, error = "unparseable", [], str(broken)
    except ModelError as failed:
        status, steps, error = "error", [], str(failed)
    return status, steps, round(time.perf_counter() - started, 3), error


def _same_step(one: PlannedStep, other: PlannedStep) -> bool:
    if one.opportunity_id is not None or other.opportunity_id is not None:
        return one.opportunity_id == other.opportunity_id
    return one.title.casefold() == other.title.casefold()


async def compare_person(model: ModelClient, person: Person, today: date) -> list[BareRun]:
    """The first plan and the plan after the event for one person who is already registered with a goal."""
    spec = person.spec
    goal = await person.call("GET", "/api/planning/goal")
    variants, opportunities = await goal_facts(goal), await catalog_facts()
    facts = await read_opportunities()
    judged_as = await read_person(person.user_id)
    hours = judged_as.hours_per_week

    request = request_text(spec, hours_per_week=hours, variants=variants, opportunities=opportunities, today=today)
    status, plan, seconds, error = await _ask(model, request)
    verdicts = check_plan(plan, opportunities=facts, person=judged_as, today=today)
    runs = [
        BareRun(
            spec.id,
            "build",
            status,
            seconds,
            open_steps=len(verdicts),
            feasible_steps=sum(v.feasible for v in verdicts),
            problems=problem_counts(verdicts),
            error=error,
        )
    ]
    if status != "ok" or not plan:
        return runs

    first = min(plan, key=lambda s: (s.week_start, s.title))
    current = [
        PlannedStep(s.key, s.title, s.kind, "done", s.opportunity_id, s.week_start, s.week_end, s.hours_planned)
        if s is first
        else s
        for s in plan
    ]
    halved = max(1, round(hours * 0.5))
    request = request_text(
        spec,
        hours_per_week=halved,
        variants=variants,
        opportunities=opportunities,
        today=today,
        event=HALVED_HOURS_EVENT.format(hours=halved, title=first.title),
        current_plan=current,
    )
    status, rebuilt, seconds, error = await _ask(model, request)
    after = replace(judged_as, hours_per_week=halved)
    verdicts = check_plan(rebuilt, opportunities=facts, person=after, today=today)
    kept = any(step.status == "done" and _same_step(step, first) for step in rebuilt)
    runs.append(
        BareRun(
            spec.id,
            "rebuild",
            status,
            seconds,
            open_steps=len(verdicts),
            feasible_steps=sum(v.feasible for v in verdicts),
            problems=problem_counts(verdicts),
            done_before=1,
            done_kept=int(kept and status == "ok"),
            error=error,
        )
    )
    return runs


async def compare(model: ModelClient, mode: CatalogMode, people: Sequence[PersonSpec]) -> list[BareRun]:
    """Runs the bare model for every person who can set their goal in this catalog."""
    runs: list[BareRun] = []
    async with AsyncTestClient(app=create_app()) as client:
        with world.frozen_today(world.TODAY):
            await world.reset_database()
            index = await world.load_catalog(mode)
            for spec in people:
                if not fits(spec.catalog, mode):
                    continue
                person = Person(client, spec, index)
                try:
                    await person.onboard()
                    await person.set_goal()
                except WorldError as error:
                    runs.append(BareRun(spec.id, "build", "error", 0.0, error=str(error)))
                    continue
                runs += await compare_person(model, person, world.TODAY)
            await world.reset_database()
    return runs


def summarize(runs: Sequence[BareRun]) -> dict[str, Any]:
    """The two numbers of the comparison and how many answers could not be used at all."""
    builds = [run for run in runs if run.stage == "build"]
    rebuilds = [run for run in runs if run.stage == "rebuild"]
    statuses: dict[str, int] = {}
    for run in runs:
        statuses[run.status] = statuses.get(run.status, 0) + 1
    return {
        "runs": len(runs),
        "statuses": dict(sorted(statuses.items())),
        "open_steps": sum(run.open_steps for run in runs),
        "feasible_steps": sum(run.feasible_steps for run in runs),
        "done_before": sum(run.done_before for run in rebuilds),
        "done_kept": sum(run.done_kept for run in rebuilds),
        "people": len(builds),
        "seconds_median": sorted(run.seconds for run in runs)[len(runs) // 2] if runs else None,
    }


def _share(hit: int, total: int) -> str:
    return f"{hit / total:.0%} ({hit} из {total})" if total else "нет данных"


def render(model_name: str, mode: CatalogMode, runs: Sequence[BareRun], service: Mapping[str, str]) -> list[str]:
    """Lines for the report. ``service`` holds the service's own two numbers for the same catalog."""
    total = summarize(runs)
    statuses = ", ".join(f"{name}: {count}" for name, count in total["statuses"].items()) or "запусков не было"
    return [
        f"Модель `{model_name}`, каталог «{mode.value}», людей: {total['people']}, запросов: {total['runs']}. "
        "Модель получила в запросе те же факты каталога и профиля, но без инструментов и без проверки кодом. "
        "Ответы проверены той же независимой проверкой, что и планы сервиса. Событие одно: один шаг выполнен, "
        "времени стало вдвое меньше.",
        "",
        "| Показатель | Сервис | Модель без инструментов |",
        "| --- | --- | --- |",
        f"| Доля выполнимых шагов | {service.get('feasible', 'нет данных')} | "
        f"{_share(total['feasible_steps'], total['open_steps'])} |",
        f"| Сохранённый прогресс после события | {service.get('preserved', 'нет данных')} | "
        f"{_share(total['done_kept'], total['done_before'])} |",
        "",
        f"Исходы запросов к модели: {statuses}. Ответ, который не удалось разобрать, отказ и превышение "
        "времени считаются запуском без единого выполнимого шага и без сохранённого прогресса.",
    ]


def as_dict(run: BareRun) -> dict[str, Any]:
    return asdict(run)
