"""The report of an evaluation run: a Markdown file for people and a JSON file with every record."""

import json
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from datetime import datetime
from typing import Any

from evaluation.metrics import Share, Summary
from evaluation.runner import RunResult
from evaluation.world import TODAY

MODE_NAMES = {
    "verified": "Сверенный каталог",
    "extended": "Каталог с синтетическим дополнением",
}
OUTCOME_NAMES = {
    "auto_applied": "применено сразу",
    "proposed": "предложена новая версия",
    "no_change": "план не изменился",
    "failed": "перестроить не удалось",
    "not_touched": "событие не дошло до плана",
}
SOURCE_NAMES = {"crawler": "сборщик", "user": "пользователь", "system": "система", "staff": "служебная кнопка"}


@dataclass(frozen=True, slots=True)
class NotMeasured:
    what: str
    why: str


def _number(value: float | None, unit: str = "") -> str:
    return "нет данных" if value is None else f"{value:g}{unit}"


def _counts(counts: Mapping[str, int], names: Mapping[str, str] | None = None) -> str:
    if not counts:
        return "нет"
    return ", ".join(f"{(names or {}).get(key, key)}: {count}" for key, count in counts.items())


def _table(header: Sequence[str], rows: Sequence[Sequence[str]]) -> list[str]:
    lines = ["| " + " | ".join(header) + " |", "| " + " | ".join("---" for _ in header) + " |"]
    lines += ["| " + " | ".join(row) + " |" for row in rows]
    return [*lines, ""]


def metrics_table(summaries: Sequence[Summary]) -> list[str]:
    """The five metrics of the specification, one column per catalog."""

    def row(name: str, how: str, values: Sequence[str]) -> list[str]:
        return [name, *values, how]

    rows = [
        row(
            "Доля выполнимых рекомендаций",
            "шаги показанных маршрутов, прошедшие независимую проверку; условные сюда не входят",
            [str(s.build.feasible) for s in summaries],
        ),
        row(
            "из остальных: условные, пробел назван",
            "шагу не хватает только навыка, который негде взять в каталоге, и маршрут прямо называет этот пробел",
            [str(s.build.conditional) for s in summaries],
        ),
        row(
            "из остальных: невыполнимые",
            "шаги с любым другим замечанием независимой проверки",
            [str(s.build.infeasible) for s in summaries],
        ),
        row(
            "Успешность перестройки",
            "пары «событие, затронутый план», где в итоговом плане нет невыполнимых шагов и всё сделанное на месте",
            [str(s.replan_success) for s in summaries],
        ),
        row(
            "Сохранённый прогресс",
            "сделанные шаги, оставшиеся в плане после события",
            [str(s.preserved_progress) for s in summaries],
        ),
        row(
            "Переиспользование",
            "средняя доля общих шагов в маршрутах целей с несколькими вариантами",
            [
                "нет данных"
                if s.build.reuse_mean is None
                else f"{s.build.reuse_mean:.0%} (маршрутов: {s.build.reuse_routes})"
                for s in summaries
            ],
        ),
        row(
            "Время до первого плана",
            "машинное время от регистрации до ответа с маршрутами, медиана и максимум",
            [f"{_number(s.build.seconds_median, ' с')} / {_number(s.build.seconds_max, ' с')}" for s in summaries],
        ),
    ]
    return _table(["Метрика", *(MODE_NAMES[s.mode] for s in summaries), "Как посчитано"], rows)


def _build_section(summary: Summary) -> list[str]:
    build = summary.build
    lines = [
        f"- Людей в прогоне: {summary.people}. Маршрут получили {build.people_with_route}, "
        f"показано маршрутов: {build.routes_shown}.",
        f"- Без маршрута остались: {', '.join(build.people_without_route) or 'никто'}.",
        f"- Маршруты, которые сервис построил, но не показал: {_counts(build.routes_not_shown)}.",
        f"- Замечания независимой проверки к показанным шагам: {_counts(build.problems)}.",
        f"- Показанных маршрутов, которые не проходят собственную проверку сервиса: "
        f"{build.routes_failing_own_validator}.",
        f"- Условных маршрутов (опираются на неподтверждённые факты): {build.conditional_routes} "
        f"из {build.routes_shown}. С шагами неизвестной трудоёмкости: {build.routes_with_unknown_hours}.",
        f"- Запросов к API до первого маршрута, медиана: {_number(build.requests_median)}.",
    ]
    if build.build_errors:
        lines.append(f"- Ошибки при построении: {'; '.join(build.build_errors)}.")
    return [*lines, ""]


def _event_section(summary: Summary) -> list[str]:
    if not summary.by_event:
        return ["События в этом каталоге не проигрывались.", ""]
    rows = [
        [
            event.event_id,
            SOURCE_NAMES.get(event.source, event.source),
            str(event.affected),
            _counts(event.outcomes, OUTCOME_NAMES),
            str(event.success),
            str(event.preserved),
        ]
        for event in summary.by_event
    ]
    lines = _table(["Событие", "Источник", "Затронуто планов", "Чем кончилось", "Успешно", "Прогресс сохранён"], rows)
    lines += [
        f"- Итоги по всем событиям: {_counts(summary.outcomes, OUTCOME_NAMES)}.",
        "- Успешность по источникам: "
        + ", ".join(f"{SOURCE_NAMES.get(source, source)} {share}" for source, share in summary.by_source.items())
        + ".",
        f"- Сделанные шаги, которые после события ещё и работают на вариант цели: {summary.useful_progress}.",
        f"- Шаги планов после событий, прошедшие независимую проверку: {summary.steps_after_events}. "
        f"Условных с названным пробелом: {summary.conditional_after_events}. "
        f"Замечания к остальным: {_counts(summary.event_problems)}.",
        f"- Перестроек, где план перестал помещаться в неделю и человеку предложена облегчённая версия "
        f"с выбором (убрать вариант, заменить шаг, добавить часы): {summary.overload_choices}. "
        "Они считаются успешными, если облегчённая версия корректна.",
        f"- Пар «событие, человек», к которым событие не относится: {summary.not_applicable}.",
        "",
    ]
    return lines


def render_markdown(
    summaries: Sequence[Summary],
    *,
    not_measured: Sequence[NotMeasured],
    generated_at: datetime,
    bare_model: Sequence[str] = (),
) -> str:
    lines = [
        "# Отчёт об оценке качества",
        "",
        f"Собран {generated_at:%d.%m.%Y %H:%M} UTC командой `make eval`. «Сегодня» в прогоне: {TODAY:%d.%m.%Y}.",
        "",
        "Набор синтетический: людей и событий придумали мы, настоящих пользователей за ними нет. "
        "Прогон идёт через HTTP API настоящего приложения на PostgreSQL. «Сверенный каталог» это только "
        "записи, сверенные вручную с сайтами источников. «Каталог с синтетическим дополнением» добавляет "
        "придуманные записи (ещё два вуза, курсы с известными часами, олимпиады с льготами, стажировки): "
        "числа в этом столбце показывают, как работает логика, а не чего хватает в настоящем каталоге.",
        "",
        "## Пять метрик",
        "",
        *metrics_table(summaries),
    ]
    for summary in summaries:
        lines += [f"## {MODE_NAMES[summary.mode]}: построение маршрутов", "", *_build_section(summary)]
        lines += [f"## {MODE_NAMES[summary.mode]}: события", "", *_event_section(summary)]
    lines += ["## Сравнение с «голой» моделью", "", *(bare_model or ["Не измерялось, причина ниже."]), ""]
    lines += ["## Что не измерено", ""]
    lines += [f"- **{item.what}.** {item.why}" for item in not_measured] or ["Всё запланированное измерено."]
    return "\n".join(lines).rstrip() + "\n"


def _plain(value: Any) -> Any:
    if isinstance(value, Share):
        return {"hit": value.hit, "total": value.total, "value": value.value}
    if isinstance(value, Mapping):
        return {str(key): _plain(item) for key, item in value.items()}
    if isinstance(value, list | tuple):
        return [_plain(item) for item in value]
    return value


def render_json(
    runs: Sequence[RunResult],
    summaries: Sequence[Summary],
    *,
    not_measured: Sequence[NotMeasured],
    generated_at: datetime,
    bare_model: Any = None,
) -> str:
    """Everything the Markdown report is made of, with every single run: refusals and failures included."""
    document = {
        "generated_at": generated_at.isoformat(),
        "today": TODAY.isoformat(),
        "summaries": [_plain(asdict(summary)) for summary in summaries],
        "not_measured": [asdict(item) for item in not_measured],
        "bare_model": bare_model,
        "runs": [
            {
                "mode": run.mode.value,
                "people": run.people,
                "builds": [asdict(record) for record in run.builds],
                "events": [asdict(record) for record in run.events],
            }
            for run in runs
        ],
    }
    return json.dumps(document, ensure_ascii=False, indent=1) + "\n"
