"""The accepted route told as a plan of action: what to do, when and how, written by the language model.

The steps, their order, dates and hours come from the planner and are not touched. The model only adds
words: a short overview, advice on how to go through each step and what to start with this week.
Every number and date in its words is checked against the plan (``domain/grounding.py``): a text with a
value the plan does not have is dropped and replaced by words written by code.
"""

from __future__ import annotations

import json
import re
import uuid
from dataclasses import dataclass
from datetime import date
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from tnavigator.config import get_settings
from tnavigator.modules.agent.application import clock
from tnavigator.modules.agent.application.ports import ChatModel, ModelUnavailableError
from tnavigator.modules.agent.domain.errors import NoAcceptedRouteError
from tnavigator.modules.agent.domain.grounding import FactLedger
from tnavigator.modules.agent.domain.texts import STRATEGY_NAMES
from tnavigator.modules.agent.infrastructure.llm import OpenAIChatModel
from tnavigator.modules.planning import interface as planning
from tnavigator.modules.profile import interface as profile

MAX_STEPS_FOR_MODEL = 30
MAX_THIS_WEEK = 4
MAX_HOW_LEN = 600
MAX_SUMMARY_LEN = 900
MAX_ADVICE_LEN = 240

_OPEN = (planning.StepStatus.PLANNED, planning.StepStatus.IN_PROGRESS)

_KIND_NAMES = {
    "olympiad": "олимпиада",
    "course": "курс",
    "exam_prep": "подготовка к экзамену",
    "internship": "стажировка",
    "project": "проект",
    "event": "мероприятие",
    "admission": "поступление",
}

_STATUS_NAMES = {
    "planned": "запланирован",
    "in_progress": "в работе",
    "done": "сделан",
    "failed": "не получился",
    "skipped": "пропущен",
    "not_needed": "больше не нужен",
}


@dataclass(frozen=True, slots=True)
class RoutePlanStep:
    step_id: uuid.UUID
    title: str
    kind: str
    status: str
    week_start: date
    week_end: date
    deadline_on: date | None
    hours_planned: int
    how: str | None
    """Advice of the model on how to go through the step. ``None`` when it gave none or failed the check."""


@dataclass(frozen=True, slots=True)
class RoutePlan:
    plan_version_id: uuid.UUID
    by_model: bool
    """False when the model is not configured or did not answer: the words are written by code."""
    summary: str
    this_week: tuple[str, ...]
    steps: tuple[RoutePlanStep, ...]


def _order(steps: tuple[planning.PlanStep, ...]) -> list[planning.PlanStep]:
    return sorted(steps, key=lambda s: (s.week_start, s.deadline_on or s.week_end, -s.priority, s.title))


def _step_line(index: int, step: planning.PlanStep) -> str:
    parts = [
        f"{index}. {step.title}",
        f"тип: {_KIND_NAMES.get(step.kind, step.kind)}",
        f"статус: {_STATUS_NAMES.get(step.status.value, step.status.value)}",
        f"недели: {step.week_start.isoformat()} — {step.week_end.isoformat()}",
        f"часов: {step.hours_planned}" if step.hours_planned else "часы неизвестны",
    ]
    if step.deadline_on:
        parts.append(f"дедлайн: {step.deadline_on.isoformat()}")
    return "; ".join(parts)


def _describe_person(snapshot: profile.ProfileSnapshot) -> str:
    parts: list[str] = []
    if snapshot.profile is not None:
        p = snapshot.profile
        parts.append(f"{'школа' if p.track == 'school' else 'колледж'}, {p.grade} класс/курс")
        parts.append(f"готов тратить {p.hours_per_week} ч в неделю")
    if snapshot.exam_scores:
        parts.append("баллы: " + ", ".join(f"{e.subject} {e.score}" for e in snapshot.exam_scores[:6]))
    if snapshot.skill_levels:
        parts.append("навыки: " + ", ".join(f"{k} (ур. {v})" for k, v in list(snapshot.skill_levels.items())[:6]))
    return "; ".join(parts) or "о человеке известно мало"


def _ledger(today: date, steps: list[planning.PlanStep], snapshot: profile.ProfileSnapshot) -> FactLedger:
    ledger = FactLedger()
    ledger.add_text(today.isoformat())
    for index, step in enumerate(steps, 1):
        ledger.add(index)
        ledger.add(
            {
                "title": step.title,
                "week_start": step.week_start.isoformat(),
                "week_end": step.week_end.isoformat(),
                "deadline_on": step.deadline_on.isoformat() if step.deadline_on else None,
                "hours": step.hours_planned,
            }
        )
    if snapshot.profile is not None:
        ledger.add(snapshot.profile.hours_per_week)
        ledger.add(snapshot.profile.grade)
    for score in snapshot.exam_scores:
        ledger.add(score.score)
    return ledger


def _prompt(
    goal: planning.Goal, version: planning.PlanVersion, steps: list[planning.PlanStep], person: str, today: date
) -> str:
    lines = "\n".join(_step_line(i, s) for i, s in enumerate(steps, 1))
    return (
        "Ты наставник сервиса «Т‑Навигатор». У человека уже есть проверенный маршрут к цели: шаги, их порядок, "
        "даты и часы посчитал планировщик, менять их нельзя. Твоя задача: объяснить, как по этому маршруту идти.\n"
        "Правила:\n"
        "- Пиши по-русски, на «ты», просто и конкретно.\n"
        "- Не придумывай новых шагов, дат, баллов, часов и льгот. Числа и даты бери только из списка шагов.\n"
        "- Для каждого незавершённого шага дай совет «как делать»: с чего начать, что подготовить, на что "
        "обратить внимание (1–3 предложения).\n"
        "- В this_week перечисли 2–4 действия, с которых стоит начать прямо сейчас.\n"
        "Верни СТРОГО JSON без markdown:\n"
        '{"summary": "2–4 предложения: общая логика маршрута и этапы", '
        '"this_week": ["...", "..."], "steps": [{"n": 1, "how": "..."}]}\n'
        f"Сегодня: {today.isoformat()}\n"
        f"Цель: {goal.title}\n"
        f"Стратегия: {STRATEGY_NAMES.get(version.strategy.value, version.strategy.value)}\n"
        f"О человеке: {person}\n"
        f"Шаги маршрута по порядку:\n{lines}"
    )


def _parse(raw: str | None) -> dict[str, Any] | None:
    if not raw:
        return None
    text = raw.strip()
    if text.startswith("```"):
        text = re.sub(r"^```[a-zA-Z]*\s*|\s*```$", "", text)
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if not match:
        return None
    try:
        parsed = json.loads(re.sub(r",(\s*[}\]])", r"\1", match.group(0)))
    except ValueError:
        return None
    return parsed if isinstance(parsed, dict) else None


def _clean(value: Any, limit: int) -> str:
    return " ".join(str(value).split())[:limit].strip() if isinstance(value, str) else ""


def _grounded(text: str, ledger: FactLedger) -> str | None:
    return text if text and not ledger.violations(text) else None


def _fallback_summary(goal: planning.Goal, steps: list[planning.PlanStep]) -> str:
    open_steps = [s for s in steps if s.status in _OPEN]
    if not open_steps:
        return f"Все шаги маршрута к цели «{goal.title}» закрыты. Дальше можно поставить новую цель."
    first = open_steps[0]
    return (
        f"Маршрут к цели «{goal.title}» идёт по шагам сверху вниз. "
        f"Начни с шага «{first.title}», дальше двигайся по списку и отмечай сделанное: "
        "так план будет перестраиваться под тебя."
    )


def _fallback_this_week(steps: list[planning.PlanStep], today: date) -> tuple[str, ...]:
    current = [s for s in steps if s.status in _OPEN and s.week_start <= today <= s.week_end]
    chosen = current or [s for s in steps if s.status in _OPEN][:1]
    return tuple(f"Заняться шагом «{s.title}»" for s in chosen[:MAX_THIS_WEEK])


async def _ask(model: ChatModel | None, prompt: str) -> str | None:
    own: OpenAIChatModel | None = None
    active = model
    if active is None:
        own = OpenAIChatModel.from_settings(get_settings())
        active = own
    if active is None:
        return None
    try:
        reply = await active.complete([{"role": "user", "content": prompt}], ())
    except ModelUnavailableError:
        return None
    finally:
        if own is not None:
            await own.aclose()
    return reply.content


async def describe_route(session: AsyncSession, user_id: uuid.UUID, *, model: ChatModel | None = None) -> RoutePlan:
    """The accepted route with the model's advice. Raises ``NoAcceptedRouteError`` without one."""
    version = await planning.get_accepted_version(session, user_id)
    goal = await planning.get_active_goal(session, user_id)
    if version is None or goal is None:
        raise NoAcceptedRouteError
    snapshot = await profile.get_snapshot(session, user_id)
    today = clock.today()
    steps = _order(version.steps)
    shown = steps[:MAX_STEPS_FOR_MODEL]
    ledger = _ledger(today, steps, snapshot)

    parsed = _parse(await _ask(model, _prompt(goal, version, shown, _describe_person(snapshot), today)))

    advice: dict[int, str] = {}
    summary: str | None = None
    this_week: tuple[str, ...] = ()
    if parsed is not None:
        summary = _grounded(_clean(parsed.get("summary"), MAX_SUMMARY_LEN), ledger)
        raw_week = parsed.get("this_week")
        if isinstance(raw_week, list):
            this_week = tuple(text for item in raw_week if (text := _grounded(_clean(item, MAX_ADVICE_LEN), ledger)))[
                :MAX_THIS_WEEK
            ]
        raw_steps = parsed.get("steps")
        if isinstance(raw_steps, list):
            for item in raw_steps:
                if not isinstance(item, dict):
                    continue
                n = item.get("n")
                how = _grounded(_clean(item.get("how"), MAX_HOW_LEN), ledger)
                if isinstance(n, int) and 1 <= n <= len(shown) and how:
                    advice[n] = how

    by_model = bool(summary or this_week or advice)
    return RoutePlan(
        plan_version_id=version.id,
        by_model=by_model,
        summary=summary or _fallback_summary(goal, steps),
        this_week=this_week or _fallback_this_week(steps, today),
        steps=tuple(
            RoutePlanStep(
                step_id=step.id,
                title=step.title,
                kind=step.kind,
                status=step.status.value,
                week_start=step.week_start,
                week_end=step.week_end,
                deadline_on=step.deadline_on,
                hours_planned=step.hours_planned,
                how=advice.get(index) if step.status in _OPEN else None,
            )
            for index, step in enumerate(steps, 1)
        ),
    )
