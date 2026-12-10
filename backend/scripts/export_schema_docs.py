"""Writes docs/database.md from the SQLAlchemy models. Run with `make schema-docs`."""

import os
from pathlib import Path

os.environ.setdefault("TNAV_ENVIRONMENT", "test")

from sqlalchemy import CheckConstraint, Index, Table, UniqueConstraint
from sqlalchemy.dialects import postgresql

from tnavigator.models import Base

TARGET = Path(__file__).resolve().parents[2] / "docs" / "database.md"

MODULES: dict[str, tuple[str, dict[str, str]]] = {
    "accounts": (
        "Аккаунты",
        {
            "users": "Учётная запись. `calendar_token` даёт личную ссылку на календарь, `is_staff` открывает служебный экран.",
            "telegram_links": "Привязка Telegram для напоминаний.",
            "telegram_link_codes": "Одноразовый код для привязки бота.",
        },
    ),
    "profile": (
        "Профиль",
        {
            "profiles": "Ответы онбординга. `grade` это класс школы или курс СПО.",
            "skills": "Справочник навыков, общий для каталога и профиля.",
            "user_skills": "Текущий уровень навыка (0 нет, 1 начальный, 2 средний, 3 продвинутый) и откуда он известен.",
            "achievements": "Достижения: выбранные из каталога, вписанные вручную и полученные из выполненных шагов.",
            "exam_scores": "Баллы экзаменов. Пробный, прогнозный и итоговый хранятся отдельными строками.",
            "feed_reactions": "Реакции в ленте для входа без цели.",
        },
    ),
    "catalog": (
        "Каталог",
        {
            "organizations": "Вузы, работодатели, площадки. `aliases` хранит разговорные названия для панели диалога.",
            "sources": "Страницы, которые обходит сборщик.",
            "programs": "Образовательные программы вузов, то есть варианты цели «поступление». `max_total_score` это шкала программы (300, 400 или 500).",
            "program_admission_stats": "Проходные баллы прошлых лет, отдельно для бюджета и платного.",
            "program_exam_requirements": "Какие экзамены нужны и минимальные баллы. `internal` это испытание самого вуза. Строки с одним номером `choice_group` это предметы на выбор, из них берётся один.",
            "opportunities": "Всё, что может стать шагом плана.",
            "opportunity_requirements": "«Требует» в едином формате.",
            "opportunity_outcomes": "«Даёт» в едином формате. Связь с `program_id` делает общие узлы вычислимыми. `confirm_min_score` задаёт подтверждающий балл ЕГЭ для льготы.",
            "opportunity_versions": "История извлечений и результат четырёх автоматических проверок. Записи со статусом `quarantined` образуют список для команды.",
        },
    ),
    "planning": (
        "Планирование",
        {
            "goals": "Цель. Активная цель у пользователя одна (частичный уникальный индекс).",
            "goal_variants": "Варианты внутри цели: программа вуза или конкретная стажировка, ровно одно из двух.",
            "plans": "План цели и указатель на принятую версию.",
            "plan_versions": "Версия плана. Несколько версий со статусом `proposed` это стратегии на сравнение, новая версия после события это перестройка. `feasibility = conditional` означает, что версия опирается на неподтверждённый факт.",
            "steps": "Шаг живёт на уровне плана, а не версии, поэтому выполненное переживает любую перестройку.",
            "plan_version_steps": "Расписание шага в конкретной версии.",
            "step_edges": "Рёбра графа: что идёт перед чем.",
            "step_variant_links": "Какому варианту служит шаг и через какой результат. Отсюда считаются общие узлы.",
        },
    ),
    "agent": (
        "Агент",
        {
            "agent_runs": "Один запуск агента.",
            "agent_run_steps": "Этапы и вызовы инструментов для разбора ошибок и метрик.",
            "chat_messages": "Панель диалога.",
        },
    ),
    "accompaniment": (
        "Сопровождение",
        {
            "events": "Всё, что может запустить перестройку. Список типов открытый, поэтому у `type` нет ограничения CHECK.",
            "event_impacts": "Какие планы затронуло событие и чем это кончилось.",
            "notifications": "Очередь напоминаний без дублей.",
            "notification_settings": "Настройки частоты напоминаний.",
            "outbox": "События, которые нельзя потерять, перед отправкой в очередь задач.",
        },
    ),
}

HEADER = """\
# Схема базы данных

Этот файл собирается из моделей командой `make schema-docs` и проверяется тестом. Руками его не правят.

В базе 34 таблицы PostgreSQL, по шести модулям. Источник правды для структуры это модели в
`backend/src/tnavigator/modules/<модуль>/infrastructure/models.py` и миграции в `backend/migrations/`.
Состав таблиц и полей согласован в [спецификации](spec.md) и меняется только через согласование.

## Общие правила

- Первичный ключ `id` типа UUID, значение по умолчанию выдаёт и приложение, и база (`gen_random_uuid()`).
- У каждой таблицы есть `created_at`, у изменяемых ещё и `updated_at`. Время хранится с часовым поясом.
- Закрытые списки значений хранятся строкой с ограничением CHECK. В коде им соответствуют перечисления
  в `domain/values.py` модуля, из них же собирается CHECK.
- Значения списков записаны латиницей. Русские названия из спецификации соответствуют им так:
  участник `participant`, призёр `prize_winner`, победитель `winner`, балл `score`, участие `participation`,
  пробный `trial`, прогнозный `predicted`, итоговый `final`.
- Таблица принадлежит одному модулю. Чужой модуль читает и меняет её только через интерфейс владельца,
  даже если на таблицу есть внешний ключ.
- Деньги хранятся целым числом рублей, трудоёмкость целым числом часов.

## Что уточнено сверх спецификации

Спецификация называет ключевые поля. При переносе в миграции добавлены только детали, без которых таблицы
не работают как задумано:

- Уникальность там, где дубль был бы ошибкой: `telegram_link_codes.code`, `sources.url`,
  `program_admission_stats (program_id, year, funding)`, `program_exam_requirements (program_id, year, subject, exam_kind)`,
  `opportunity_versions (opportunity_id, version)`, `plan_versions (plan_id, number)`, `agent_run_steps (run_id, seq)`,
  `event_impacts (event_id, plan_id)`, `step_edges (plan_version_id, from_step_id, to_step_id)`.
- Уникальность `notifications (user_id, kind, step_id, scheduled_at)` считает пустой `step_id` обычным значением
  (`NULLS NOT DISTINCT`), иначе недельная сводка без шага могла бы задвоиться. Для этого нужен PostgreSQL 15 или новее.
- Проверки диапазонов: уровень навыка 0–3, балл экзамена 0–100, класс 1–11, неотрицательные деньги и часы,
  ребро графа не ведёт из шага в него же.
- Поля, для которых спецификация не задаёт закрытый список, оставлены строкой без CHECK:
  `sources.kind`, `sources.last_status`, `programs.level`, `opportunities.audience_track`, `opportunities.format`,
  `goal_variants.status`, `steps.kind`, `agent_runs.status`, `events.type`, `notifications.channel`,
  `notifications.status`. Значения определяет тред, который реализует модуль.

## Открытый вопрос по схеме

У `achievements.result` есть значение «балл», но поля для самого числа в согласованной схеме нет.
Каркас схему не меняет. Если число нужно хранить, это отдельное согласование.
"""


def _column_type(table: Table, name: str) -> str:
    return table.c[name].type.compile(dialect=postgresql.dialect()).lower()  # type: ignore[no-untyped-call]


def _column_notes(table: Table, name: str) -> str:
    column = table.c[name]
    notes: list[str] = []
    if column.primary_key:
        notes.append("первичный ключ")
    for foreign_key in column.foreign_keys:
        on_delete = f", при удалении {foreign_key.ondelete}" if foreign_key.ondelete else ""
        notes.append(f"ссылка на `{foreign_key.column.table.name}.{foreign_key.column.name}`{on_delete}")
    if column.unique:
        notes.append("уникальное")
    if column.server_default is not None:
        default = str(getattr(column.server_default, "arg", ""))
        notes.append(f"по умолчанию `{default}`")
    return "; ".join(notes)


def _render_table(table: Table, description: str) -> str:
    lines = [
        f"### `{table.name}`",
        "",
        description,
        "",
        "| Поле | Тип | Пусто | Примечание |",
        "| --- | --- | --- | --- |",
    ]
    for column in table.columns:
        nullable = "да" if column.nullable else "нет"
        lines.append(
            f"| `{column.name}` | {_column_type(table, column.name)} | {nullable} | {_column_notes(table, column.name)} |"
        )

    rules: list[str] = []
    for constraint in sorted(table.constraints, key=lambda c: str(c.name)):
        if isinstance(constraint, UniqueConstraint) and len(constraint.columns) > 1:
            columns = ", ".join(f"`{c.name}`" for c in constraint.columns)
            rules.append(f"Уникальность по ({columns}).")
        elif isinstance(constraint, CheckConstraint):
            rules.append(f"Проверка: `{constraint.sqltext}`.")
    for index in sorted(table.indexes, key=lambda i: str(i.name)):
        if _is_partial(index):
            columns = ", ".join(f"`{c.name}`" for c in index.columns)
            kind = "Уникальный индекс" if index.unique else "Индекс"
            rules.append(f"{kind} по ({columns}) для строк, где `{index.dialect_options['postgresql']['where']}`.")
    if rules:
        lines += ["", *[f"- {rule}" for rule in rules]]
    return "\n".join(lines)


def _is_partial(index: Index) -> bool:
    return index.dialect_options["postgresql"]["where"] is not None


def render() -> str:
    tables = Base.metadata.tables
    documented = {name for _, names in MODULES.values() for name in names}
    if documented != set(tables):
        raise SystemExit(f"Describe every table exactly once: {documented ^ set(tables)}")

    parts = [HEADER]
    for title, names in MODULES.values():
        parts.append(f"## {title}\n")
        parts.extend(_render_table(tables[name], description) + "\n" for name, description in names.items())
    return "\n".join(parts)


def main() -> None:
    TARGET.write_text(render())
    print(f"Wrote {TARGET}")  # noqa: T201


if __name__ == "__main__":
    main()
