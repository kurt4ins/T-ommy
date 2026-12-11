"""Interactive CLI consultant powered by Hades with PostgreSQL profile & catalog grounding.

Run from ``backend/``:
    python -m tnavigator.modules.agent.infrastructure.cli_bot --email student@example.com
"""

from __future__ import annotations

import argparse
import asyncio
import uuid
from typing import Any

from sqlalchemy import select

from tnavigator.config import get_settings
from tnavigator.db import get_engine, session_scope
from tnavigator.modules.accounts.infrastructure.models import UserModel
from tnavigator.modules.agent.application.ports import ModelUnavailableError
from tnavigator.modules.agent.infrastructure.llm import OpenAIChatModel
from tnavigator.modules.catalog import interface as catalog
from tnavigator.modules.profile import interface as profile


async def _load_user_context(user_id: uuid.UUID | None, email: str | None) -> str:
    if user_id is None and not email:
        return ""
    async with session_scope() as session:
        uid = user_id
        if uid is None and email:
            uid = await session.scalar(select(UserModel.id).where(UserModel.email == email.strip().casefold()))
        if uid is None:
            return ""
        snap = await profile.get_snapshot(session, uid)
        if snap.profile is None:
            return ""
        p = snap.profile
        track = "школа" if p.track == "school" else "СПО"
        parts = [f"Обучение: {track}, {p.grade} кл/курс", f"Регион: {p.region}", f"Часов/нед: {p.hours_per_week}"]
        if snap.exam_scores:
            parts.append("Экзамены: " + ", ".join(f"{e.subject} {e.score}" for e in snap.exam_scores[:6]))
        if snap.achievements:
            parts.append("Достижения: " + ", ".join(a.title for a in snap.achievements[:4]))
        return "Профиль пользователя: " + "; ".join(parts)


async def _catalog_context(question: str) -> str:
    async with session_scope() as session:
        programs = await catalog.search_programs(session, text=question, limit=5)
        if not programs:
            programs = await catalog.search_programs(session, limit=5)
        opps = await catalog.search_opportunities(
            session,
            catalog.OpportunityFilter(kinds=(catalog.OpportunityKind.INTERNSHIP,)),
            limit=5,
        )
    lines: list[str] = []
    if programs:
        prog_str = "; ".join(f"{p.organization_name} — {p.name} ({p.code or ''})" for p in programs)
        lines.append("Программы вузов: " + prog_str)
    if opps:
        lines.append("Стажировки: " + "; ".join(f"{o.organization_name} — {o.title}" for o in opps))
    return "\n".join(lines)


async def _ask_once(
    model: OpenAIChatModel,
    question: str,
    history: list[dict[str, Any]],
    user_ctx: str,
) -> str:
    cat_ctx = await _catalog_context(question)
    system = (
        "Ты — консультант Т-Навигатора (Hades). Отвечай по-русски, кратко и по делу, опираясь на профиль и каталог.\n"
        + (f"\n{user_ctx}" if user_ctx else "")
        + (f"\n{cat_ctx}" if cat_ctx else "")
    )
    messages: list[dict[str, Any]] = [
        {"role": "system", "content": system},
        *history[-16:],
        {"role": "user", "content": question},
    ]
    reply = await model.complete(messages, ())
    return (reply.content or "").strip()


async def _run(question: str | None, user_id: str | None, email: str | None) -> None:
    model = OpenAIChatModel.from_settings(get_settings())
    if model is None:
        print("Hades не настроен: укажи TNAV_LLM_BASE_URL, TNAV_LLM_API_KEY и TNAV_LLM_MODEL в .env.")  # noqa: T201
        return
    uid = uuid.UUID(user_id) if user_id else None
    user_ctx = await _load_user_context(uid, email)
    if (uid or email) and not user_ctx:
        print("Предупреждение: профиль пользователя в БД не найден, работаю без персонализации.")  # noqa: T201
    try:
        if question:
            print(await _ask_once(model, question, [], user_ctx))  # noqa: T201
            return
        print(f"Чат с {model.name}. Введи exit для выхода.")  # noqa: T201
        history: list[dict[str, Any]] = []
        while True:
            try:
                q = (await asyncio.to_thread(input, "\nВы: ")).strip()
            except (EOFError, KeyboardInterrupt):
                return
            if q.lower() in {"exit", "quit"}:
                return
            if not q:
                continue
            try:
                ans = await _ask_once(model, q, history, user_ctx)
            except ModelUnavailableError as error:
                print(f"Ошибка модели: {error}")  # noqa: T201
                continue
            print(f"\nБот: {ans}")  # noqa: T201
            history.extend([{"role": "user", "content": q}, {"role": "assistant", "content": ans}])
    finally:
        await model.aclose()
        await get_engine().dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description="CLI-бот Т-Навигатора на базе Hades.")
    parser.add_argument("-q", "--question", help="Одиночный вопрос")
    parser.add_argument("--user-id", help="UUID пользователя")
    parser.add_argument("--email", help="Email пользователя")
    args = parser.parse_args()
    asyncio.run(_run(args.question, args.user_id, args.email))


if __name__ == "__main__":
    main()
