"""Dynamic AI interview powered by Hades: live follow-up questions and university-vs-internship comparison."""

from __future__ import annotations

import json
import re
import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from tnavigator.config import get_settings
from tnavigator.modules.agent.application.ports import ChatModel, ModelUnavailableError
from tnavigator.modules.agent.infrastructure.llm import OpenAIChatModel
from tnavigator.modules.catalog import interface as catalog
from tnavigator.modules.profile import interface as profile

MAX_FOLLOW_UPS = 4
MIN_TURNS_TO_FINISH = 2
MIN_STEM_WORD_LEN = 4
FALLBACK_STEM_LEN = 3
MIN_NORM_QUESTION_LEN = 8
MIN_QUESTION_BODY_LEN = 10
DUPLICATE_OVERLAP_THRESHOLD = 0.6
MAX_STEP_TITLE_LEN = 52
MIN_ROADMAP_STEPS = 2
MIN_ROADMAPS = 2

_FILLER_STEMS = frozenset({
    "какие", "какой", "какая", "каких", "именн", "счита", "рамка", "проце",
    "текущ", "учебы", "учебе", "вашег", "твоем", "твоег", "наибо", "самым",
    "самые", "котор", "когда", "почем", "зачем",
})


@dataclass(frozen=True, slots=True)
class InterviewTurn:
    question: str
    answer: str


@dataclass(frozen=True, slots=True)
class InterviewQuestionResult:
    done: bool
    question: str | None


@dataclass(frozen=True, slots=True)
class InterviewRoadmapStep:
    title: str
    description: str


@dataclass(frozen=True, slots=True)
class InterviewRoadmap:
    id: str
    title: str
    summary: str
    workload: str
    tradeoff: str
    steps: tuple[InterviewRoadmapStep, ...]


@dataclass(frozen=True, slots=True)
class InterviewProgramItem:
    id: str
    organization: str
    name: str
    code: str | None
    url: str | None


@dataclass(frozen=True, slots=True)
class InterviewOpportunityItem:
    id: str
    organization: str
    title: str
    kind: str
    url: str | None
    format: str | None


@dataclass(frozen=True, slots=True)
class InterviewResult:
    strengths_summary: str
    next_steps: tuple[str, ...]
    roadmaps: tuple[InterviewRoadmap, ...]
    universities: tuple[InterviewProgramItem, ...]
    internships: tuple[InterviewOpportunityItem, ...]


def _norm_question(text: str) -> str:
    return " ".join(re.findall(r"[а-яёa-z0-9]+", text.casefold()))


def _question_stems(text: str) -> set[str]:
    words = re.findall(r"[а-яёa-z0-9]+", text.casefold())
    stems = {w[:5] for w in words if len(w) >= MIN_STEM_WORD_LEN} - _FILLER_STEMS
    return stems or {w[:4] for w in words if len(w) >= FALLBACK_STEM_LEN}


def _is_duplicate(candidate: str, asked: list[str]) -> bool:
    cand_norm = _norm_question(candidate)
    if len(cand_norm) < MIN_NORM_QUESTION_LEN:
        return True
    cand_stems = _question_stems(candidate)
    for prev in asked:
        if cand_norm == _norm_question(prev):
            return True
        prev_stems = _question_stems(prev)
        if cand_stems and prev_stems:
            overlap = len(cand_stems & prev_stems) / min(len(cand_stems), len(prev_stems))
            if overlap >= DUPLICATE_OVERLAP_THRESHOLD:
                return True
    return False


def _extract_question_or_done(raw: str, *, can_finish: bool) -> tuple[bool, str | None]:
    text = raw.strip()
    if not text:
        return False, None
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if match:
        try:
            parsed = json.loads(match.group(0))
            if isinstance(parsed, dict):
                if parsed.get("done") is True and can_finish:
                    return True, None
                q_val = parsed.get("question")
                if isinstance(q_val, str) and q_val.strip():
                    text = q_val.strip()
        except ValueError:
            pass

    cleaned_upper = text.strip(" \t\n\"'«».*").upper()
    if can_finish and (
        cleaned_upper in {"ГОТОВО", "DONE", "ДОСТАТОЧНО", "ХВАТИТ"}
        or cleaned_upper.startswith(("ГОТОВО.", "ГОТОВО!", "DONE."))
    ):
        return True, None

    joined = " ".join(line.strip() for line in text.splitlines() if line.strip())
    joined = re.sub(
        r"^(?:интервьюер|вопрос(?:\s*\d+)?|следующий вопрос|assistant)\s*[:—-]\s*",
        "",
        joined,
        flags=re.IGNORECASE,
    ).strip(" \"'«»*")
    if "?" not in joined:
        return False, None

    before_q = joined.split("?", 1)[0].strip()
    sentences = [s.strip() for s in re.split(r"(?<=[.!])\s+", before_q) if s.strip()]
    question_body = sentences[-1] if sentences else before_q
    question_body = re.sub(r"^[-•*\d.)\s]+", "", question_body).strip(" \"'«»*")
    question_body = re.sub(
        r"^(?:конечно,?\s*|спасибо,?\s*|понял(?:а)?,?\s*|отлично,?\s*|хорошо,?\s*|а\s+)+",
        "",
        question_body,
        flags=re.IGNORECASE,
    ).strip()
    if question_body:
        question_body = question_body[0].upper() + question_body[1:]
    if len(question_body) < MIN_QUESTION_BODY_LEN:
        return False, None
    return False, question_body[:240].rstrip("?.! ") + "?"


def _describe_snapshot(snapshot: profile.ProfileSnapshot) -> str:
    parts: list[str] = []
    if snapshot.profile is not None:
        p = snapshot.profile
        track_label = "школа" if p.track == "school" else "СПО/колледж"
        parts.append(f"Обучение: {track_label}, {p.grade} класс/курс")
        parts.append(f"Регион: {p.region}")
        parts.append(f"Время в неделю: {p.hours_per_week} ч")
        parts.append("Платное обучение рассматривает" if p.paid_tuition else "Ориентируется на бюджет")
    if snapshot.exam_scores:
        scores = ", ".join(f"{e.subject}: {e.score}" for e in snapshot.exam_scores[:6])
        parts.append(f"Баллы экзаменов: {scores}")
    if snapshot.achievements:
        ach = ", ".join(a.title for a in snapshot.achievements[:4])
        parts.append(f"Достижения: {ach}")
    if snapshot.skills:
        top_skills = ", ".join(f"{k} (ур. {v})" for k, v in list(snapshot.skills.items())[:6])
        parts.append(f"Навыки: {top_skills}")
    return "; ".join(parts) if parts else "данные профиля минимальны"


def _flatten_text(value: Any) -> str:
    if isinstance(value, str):
        return " ".join(value.split()).strip()
    if isinstance(value, dict):
        return " ".join(p for p in (_flatten_text(v) for v in value.values()) if p)
    if isinstance(value, list):
        return " ".join(p for p in (_flatten_text(v) for v in value) if p)
    return str(value).strip() if value is not None else ""


def _clean_step_pair(raw_step: Any, index: int) -> InterviewRoadmapStep | None:
    if isinstance(raw_step, dict):
        raw_title = _flatten_text(raw_step.get("title") or raw_step.get("name") or raw_step.get("step"))
        raw_desc = _flatten_text(
            raw_step.get("description") or raw_step.get("details") or raw_step.get("action") or raw_step.get("text")
        )
    else:
        raw_title = ""
        raw_desc = _flatten_text(raw_step)

    raw_title = re.sub(r"^(?:шаг\s*\d+[:.)-]?\s*|\d+[.)]\s*|[-•]\s*)", "", raw_title, flags=re.IGNORECASE).strip()
    raw_desc = re.sub(r"^(?:шаг\s*\d+[:.)-]?\s*|\d+[.)]\s*|[-•]\s*)", "", raw_desc, flags=re.IGNORECASE).strip()
    if not raw_title and not raw_desc:
        return None
    if not raw_title:
        raw_title = " ".join(raw_desc.split()[:4]).rstrip(",.:;—-")
    if not raw_desc:
        raw_desc = raw_title
    if len(raw_title) > MAX_STEP_TITLE_LEN:
        raw_title = " ".join(raw_title.split()[:4]).rstrip(",.:;—-") or raw_title[:50]
    return InterviewRoadmapStep(
        title=(raw_title[:95] or f"Этап {index}"),
        description=(raw_desc[:480] or raw_title[:95]),
    )


async def _complete_with_model(model: ChatModel | None, messages: list[dict[str, Any]]) -> str | None:
    own_model: OpenAIChatModel | None = None
    active = model
    if active is None:
        own_model = OpenAIChatModel.from_settings(get_settings())
        active = own_model
    if active is None:
        return None
    try:
        reply = await active.complete(messages, ())
        return reply.content
    except ModelUnavailableError:
        return None
    finally:
        if own_model is not None:
            await own_model.aclose()


async def next_question(
    session: AsyncSession,
    user_id: uuid.UUID,
    *,
    kind: str,
    focus: str,
    strengths: list[str],
    history: list[InterviewTurn],
    model: ChatModel | None = None,
) -> InterviewQuestionResult:
    """Generate the next interview question dynamically via Hades based on previous answers."""
    if len(history) >= MAX_FOLLOW_UPS:
        return InterviewQuestionResult(done=True, question=None)

    snapshot = await profile.get_snapshot(session, user_id)
    profile_summary = _describe_snapshot(snapshot)
    asked = [turn.question for turn in history]
    can_finish = len(history) >= MIN_TURNS_TO_FINISH
    step_num = len(history) + 1

    if kind == "both":
        target_goal = "подобрать и сравнить программы в вузе и стажировки"
        growth_hint = "экзамены/предметы для вуза и практические навыки для стажировки"
        choice_hint = "совмещении учёбы в вузе и первой стажировки"
    elif kind == "university":
        target_goal = "подобрать программу в вузе и план поступления"
        growth_hint = "экзамены, профильные предметы или пробелы"
        choice_hint = "вузовской программы (теория, наука или проекты)"
    else:
        target_goal = "подобрать стажировку и план подготовки"
        growth_hint = "недостающие технические навыки или практику"
        choice_hint = "стажировки и команды"

    angles = {
        0: f"Узнай, что именно кандидат уже пробовал делать или изучать в теме «{focus}».",
        1: "Углубись в конкретику последнего ответа: спроси про инструмент, проект, предмет или любимые задачи.",
        2: f"Если картина уже полная — ответь ГОТОВО. Иначе спроси про зону роста ({growth_hint}).",
        3: f"Если данных достаточно — ответь ГОТОВО. Иначе спроси про главный критерий при выборе {choice_hint}.",
    }

    system_prompt = (
        f"Ты — дружелюбный ИИ-наставник «Т‑Навигатора», проводишь короткое собеседование (вопрос {step_num} из 4), "
        f"чтобы {target_goal}.\n"
        f"Профиль кандидата: {profile_summary}.\n"
        "Правила:\n"
        "- Обращайся ТОЛЬКО на «ты».\n"
        "- Задавай РОВНО ОДИН конкретный вопрос (10–20 слов), опираясь на слова кандидата.\n"
        "- Без вводных слов («Конечно», «Отлично») и без повторов уже заданных вопросов.\n"
        "- Выведи ТОЛЬКО вопрос со знаком «?» на конце (или одно слово ГОТОВО, если разрешено).\n"
        f"Задача шага: {angles[len(history)]}"
    )

    intro = f"Привет! Хочу {target_goal}, интересна тема «{focus}»."
    if strengths and not history:
        intro += f" Сильные стороны: {', '.join(strengths)}."

    messages: list[dict[str, Any]] = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": intro},
    ]
    for idx, turn in enumerate(history):
        messages.append({"role": "assistant", "content": turn.question})
        ans = f"[Сильные стороны: {', '.join(strengths)}] {turn.answer}" if idx == 0 and strengths else turn.answer
        messages.append({"role": "user", "content": ans})

    for attempt in range(3):
        call_messages = list(messages)
        if attempt > 0:
            forbid = "; ".join(f"«{q}»" for q in asked) if asked else "повторы"
            call_messages.append({
                "role": "system",
                "content": (
                    f"Предыдущий вопрос не подошёл ({forbid}). "
                    "Сформулируй другой конкретный вопрос со знаком «?»."
                ),
            })
        raw = await _complete_with_model(model, call_messages)
        if raw is None:
            break
        done, q = _extract_question_or_done(raw, can_finish=can_finish)
        if done:
            return InterviewQuestionResult(done=True, question=None)
        if q and not _is_duplicate(q, asked):
            return InterviewQuestionResult(done=False, question=q)

    if len(history) >= 1:
        return InterviewQuestionResult(done=True, question=None)
    return InterviewQuestionResult(
        done=False,
        question=f"Что именно в теме «{focus}» ты уже пробовал делать на практике или изучать?",
    )


def _fallback_roadmaps(kind: str, focus: str, strengths_text: str, hours: int) -> tuple[InterviewRoadmap, ...]:
    wl = f"Ориентир {hours} ч/нед."
    adm = InterviewRoadmap(
        id="admission",
        title="Поступление в вуз",
        summary=f"Опора на сильные стороны ({strengths_text}) для поступления по направлению «{focus}».",
        workload=wl,
        tradeoff="Фундаментальная подготовка и диплом, но первый коммерческий опыт позже, чем на стажировке.",
        steps=(
            InterviewRoadmapStep("Выбрать программы", f"Сравни 2–3 профильные программы по теме «{focus}»."),
            InterviewRoadmapStep("Закрыть пробелы", "Разбери сложные темы в профильных предметах и ЕГЭ."),
            InterviewRoadmapStep(
                "Проверить олимпиады",
                "Поучаствуй в перечневых олимпиадах для льгот при поступлении.",
            ),
            InterviewRoadmapStep("Подать документы", "Сверь проходные баллы и подай заявления в выбранные вузы."),
        ),
    )
    prac = InterviewRoadmap(
        id="practice",
        title="Выход на стажировку",
        summary=f"Быстрый практический трек к первой стажировке в теме «{focus}».",
        workload=wl,
        tradeoff="Быстрый командный опыт в индустрии, но меньше академической теории.",
        steps=(
            InterviewRoadmapStep("Собрать пет-проект", f"Сделай небольшой проект по теме «{focus}» на GitHub."),
            InterviewRoadmapStep("Подтянуть алгоритмы", "Прорешай базовые задачи отбора и повтори структуры данных."),
            InterviewRoadmapStep("Оформить резюме", f"Подчеркни сильные стороны ({strengths_text}) и результаты."),
            InterviewRoadmapStep("Пройти отбор", "Подай заявки в стажёрские программы и пройди техническое интервью."),
        ),
    )
    hyb = InterviewRoadmap(
        id="hybrid",
        title="Вуз + подготовка к стажировке",
        summary="Поступление на профильную программу и параллельный выход на стажировку.",
        workload=wl,
        tradeoff="Максимальные перспективы, но выше нагрузка — важно контролировать часы в неделю.",
        steps=(
            InterviewRoadmapStep("Поступить на профиль", "Выбери вуз с проектными лабораториями и партнёрствами."),
            InterviewRoadmapStep("Собрать портфолио", "Переиспользуй учебные проекты как кейсы для стажировки."),
            InterviewRoadmapStep("Выбрать окно стажировки", "Подготовься к летнему набору после 1–2 курса."),
            InterviewRoadmapStep("Совместить график", "Согласуй гибкий график 20 ч/нед. с учебной программой."),
        ),
    )
    return (prac, adm, hyb) if kind == "internship" else (adm, prac, hyb)


def _parse_complete_reply(
    raw: str | None,
    hours: int,
) -> tuple[str, list[str], list[InterviewRoadmap]]:
    summary_text = ""
    steps_list: list[str] = []
    roadmaps: list[InterviewRoadmap] = []
    if not raw:
        return summary_text, steps_list, roadmaps

    cleaned = re.sub(r",(\s*[}\]])", r"\1", raw)
    match = re.search(r"\{.*\}", cleaned, re.DOTALL)
    try:
        parsed = json.loads(match.group(0) if match else cleaned)
    except ValueError:
        return summary_text, steps_list, roadmaps

    if not isinstance(parsed, dict):
        return summary_text, steps_list, roadmaps

    summary_text = _flatten_text(parsed.get("strengths_summary"))
    raw_next = parsed.get("next_steps")
    if isinstance(raw_next, list):
        steps_list = [s for s in (_flatten_text(x) for x in raw_next) if s][:5]

    raw_routes = parsed.get("routes")
    if isinstance(raw_routes, list):
        for idx, item in enumerate(raw_routes[:4]):
            if not isinstance(item, dict):
                continue
            rid = re.sub(r"[^a-z0-9_-]", "", str(item.get("id") or "").casefold()) or f"route-{idx + 1}"
            raw_steps = item.get("steps")
            if not isinstance(raw_steps, list):
                continue
            cleaned_steps = tuple(
                s for i, rs in enumerate(raw_steps[:6], 1) if (s := _clean_step_pair(rs, i)) is not None
            )
            if len(cleaned_steps) < MIN_ROADMAP_STEPS:
                continue
            roadmaps.append(
                InterviewRoadmap(
                    id=rid,
                    title=_flatten_text(item.get("title"))[:95] or "Персональный маршрут",
                    summary=_flatten_text(item.get("summary"))[:320] or "Маршрут по итогам собеседования.",
                    workload=_flatten_text(item.get("workload"))[:100] or f"Ориентир {hours} ч/нед.",
                    tradeoff=_flatten_text(item.get("tradeoff"))[:200] or "С учётом твоих ограничений.",
                    steps=cleaned_steps,
                )
            )
    return summary_text, steps_list, roadmaps


async def complete_interview(
    session: AsyncSession,
    user_id: uuid.UUID,
    *,
    kind: str,
    focus: str,
    strengths: list[str],
    history: list[InterviewTurn],
    model: ChatModel | None = None,
) -> InterviewResult:
    """Analyze the interview via Hades and return strengths, next steps, comparison roadmaps, and catalog matches."""
    snapshot = await profile.get_snapshot(session, user_id)
    profile_summary = _describe_snapshot(snapshot)
    hours = snapshot.profile.hours_per_week if snapshot.profile else 6

    programs_raw = await catalog.search_programs(session, text=focus, limit=6)
    if not programs_raw:
        programs_raw = await catalog.search_programs(session, limit=6)

    opps_raw = await catalog.search_opportunities(
        session,
        catalog.OpportunityFilter(kinds=(catalog.OpportunityKind.INTERNSHIP,)),
        limit=6,
    )

    universities = tuple(
        InterviewProgramItem(
            id=str(p.id),
            organization=p.organization_name,
            name=p.name,
            code=p.code,
            url=p.sources[0] if p.sources else None,
        )
        for p in programs_raw[:5]
    )
    internships = tuple(
        InterviewOpportunityItem(
            id=str(o.id),
            organization=o.organization_name,
            title=o.title,
            kind=o.kind.value,
            url=o.url,
            format=o.format.value if o.format else None,
        )
        for o in opps_raw[:5]
    )

    dialogue = "\n".join(f"- Вопрос: {t.question}\n  Ответ: {t.answer}" for t in history) or focus
    strengths_text = ", ".join(strengths) if strengths else focus

    prompt = (
        "Ты ИИ-архитектор маршрутов «Т‑Навигатора». По профилю и диалогу собеседования:\n"
        "1) сформулируй сильные стороны (strengths_summary: 2-3 предложения на русском, на «ты»),\n"
        "2) напиши 4 шага «что делать дальше» (next_steps),\n"
        "3) заполни 3 дорожные карты для сравнения: «admission» (вуз), «practice» (стажировка), «hybrid» (совмещение) "
        "с полем tradeoff (сравнение плюсов/рисков вуз vs стажировка) и 4 шагами [{title, description}].\n"
        "Верни СТРОГО JSON без markdown:\n"
        '{"strengths_summary": "...", "next_steps": ["...", "...", "...", "..."], '
        '"routes": [{"id": "admission", "title": "...", "summary": "...", "workload": "...", "tradeoff": "...", '
        '"steps": [{"title": "...", "description": "..."}]}, '
        '{"id": "practice", ...}, {"id": "hybrid", ...}]}\n'
        f"Профиль: {profile_summary}\n"
        f"Фокус: {focus}\n"
        f"Выбранные сильные стороны: {strengths_text}\n"
        f"Диалог:\n{dialogue}\n"
        f"Вузы в каталоге: {', '.join(u.organization + ' — ' + u.name for u in universities[:3]) or 'нет'}\n"
        f"Стажировки в каталоге: {', '.join(i.organization + ' — ' + i.title for i in internships[:3]) or 'нет'}"
    )

    raw = await _complete_with_model(model, [{"role": "user", "content": prompt}])
    summary_text, steps_list, roadmaps = _parse_complete_reply(raw, hours)

    if not summary_text:
        summary_text = f"Твоя опора сейчас — {strengths_text}. Это хорошая база для роста в направлении «{focus}»."
    if not steps_list:
        steps_list = [
            f"Опирайся на сильные стороны ({strengths_text}) и выбери 2–3 цели в направлении «{focus}».",
            "Сверь требования ЕГЭ/олимпиад для вузов и базовый стек для стажировок.",
            "Сделай небольшой практический проект или реши подборку задач по теме.",
            "Сравни нагрузку маршрутов и выбери основной план в Т‑Навигаторе.",
        ]
    final_roadmaps = (
        tuple(roadmaps)
        if len(roadmaps) >= MIN_ROADMAPS
        else _fallback_roadmaps(kind, focus, strengths_text, hours)
    )

    return InterviewResult(
        strengths_summary=summary_text,
        next_steps=tuple(steps_list),
        roadmaps=final_roadmaps,
        universities=universities,
        internships=internships,
    )
