"""``make eval``: builds plans for the synthetic people, plays the events and writes the report.

Runs against its own database (``tnavigator_eval`` by default, created and migrated here), never
the working one. Needs only PostgreSQL. The model key is optional: without it the comparison with
a bare model is skipped and the report says so.
"""

import argparse
import asyncio
import logging
import os
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

DEFAULT_DATABASE_URL = "postgresql+asyncpg://tnav:tnav@localhost:5432/tnavigator_eval"
BACKEND_DIR = Path(__file__).resolve().parent.parent
DEFAULT_REPORT_DIR = BACKEND_DIR.parent / "docs" / "evaluation"

# Settings are read on import, so the environment is prepared before the application is imported.
os.environ["TNAV_ENVIRONMENT"] = "test"
os.environ["TNAV_DATABASE_URL"] = os.environ.get("TNAV_EVAL_DATABASE_URL", DEFAULT_DATABASE_URL)
os.environ.setdefault("TNAV_JWT_SECRET", "evaluation-secret-not-used-anywhere-else")

from sqlalchemy import text  # noqa: E402
from sqlalchemy.ext.asyncio import create_async_engine  # noqa: E402

from evaluation import bare_model, metrics, report, runner  # noqa: E402
from evaluation.dataset import CatalogMode, load_events, load_people  # noqa: E402
from tnavigator.config import get_settings  # noqa: E402


async def ensure_database(url: str) -> None:
    """Creates the evaluation database when it is not there yet and brings it to the current schema."""
    server, name = url.rsplit("/", 1)
    if not name.endswith(("_eval", "_test")):
        raise SystemExit(f"Refusing to use database {name!r}: its name must end with _eval or _test")
    engine = create_async_engine(f"{server}/postgres", isolation_level="AUTOCOMMIT")
    try:
        async with engine.connect() as connection:
            exists = await connection.scalar(text("SELECT 1 FROM pg_database WHERE datname = :name"), {"name": name})
            if not exists:
                await connection.execute(text(f'CREATE DATABASE "{name}"'))
    finally:
        await engine.dispose()
    migrated = subprocess.run(  # noqa: ASYNC221 - Alembic the way a developer runs it
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=BACKEND_DIR,
        env=os.environ.copy(),
        capture_output=True,
        text=True,
        check=False,
    )
    if migrated.returncode != 0:
        raise SystemExit(f"Migrations failed:\n{migrated.stdout}\n{migrated.stderr}")


def _not_measured(model_used: bool) -> list[report.NotMeasured]:
    items = [
        report.NotMeasured(
            "Планы, собранные агентом",
            "Маршруты в прогоне строит планировщик напрямую, через тот же API, что и сайт. Агент на языковой "
            "модели (подбор кандидатов, объяснения, разговор) этим прогоном не оценивался"
            + (
                "."
                if model_used
                else ": без ключа модели каждый его запуск честно завершается отказом, а описание перестройки "
                "остаётся тем, что собрал планировщик."
            ),
        ),
        report.NotMeasured(
            "Время до первого плана у живого человека",
            "Измерено только время работы сервиса от регистрации до ответа с маршрутами и число запросов. "
            "Сколько минут уходит у человека на анкету, покажет только пилот.",
        ),
        report.NotMeasured(
            "Поведение настоящих пользователей",
            "Все люди и события в наборе придуманы. Удержание, принятие предложений и польза напоминаний "
            "не измерялись.",
        ),
    ]
    if not model_used:
        items.insert(
            0,
            report.NotMeasured(
                "Сравнение с «голой» моделью",
                "Не заданы TNAV_LLM_API_KEY и TNAV_LLM_MODEL, поэтому к модели не было ни одного запроса. "
                "Код сравнения готов и проверен на подставной модели: задайте ключ и повторите `make eval`.",
            ),
        )
    return items


async def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m evaluation", description=__doc__)
    parser.add_argument("--mode", choices=[m.value for m in CatalogMode], action="append", help="Catalog to run on")
    parser.add_argument("--out", type=Path, default=DEFAULT_REPORT_DIR, help="Folder for report.md and report.json")
    parser.add_argument("--no-model", action="store_true", help="Skip the bare model even when a key is set")
    arguments = parser.parse_args()
    modes = [CatalogMode(m) for m in arguments.mode] if arguments.mode else list(CatalogMode)

    logging.disable(logging.WARNING)
    settings = get_settings()
    await ensure_database(settings.database_url)
    people, events = load_people(), load_events()

    runs, summaries = [], []
    for mode in modes:
        print(f"[{mode.value}] {len(people)} people, {len(events)} events", flush=True)
        result = await runner.run(mode, people, events, progress=lambda line: print(f"  {line}", flush=True))
        runs.append(result)
        summaries.append(metrics.summarize(result))

    model = None if arguments.no_model else bare_model.model_from_settings(settings)
    bare_lines: list[str] = []
    bare_json = None
    if model is not None:
        mode = modes[-1]
        print(f"[{mode.value}] bare model {settings.llm_model}", flush=True)
        bare_runs = await bare_model.compare(model, mode, people)
        service = {"feasible": str(summaries[-1].build.feasible), "preserved": str(summaries[-1].preserved_progress)}
        bare_lines = bare_model.render(settings.llm_model or "", mode, bare_runs, service)
        bare_json = {
            "model": settings.llm_model,
            "mode": mode.value,
            "summary": bare_model.summarize(bare_runs),
            "runs": [bare_model.as_dict(run) for run in bare_runs],
        }

    generated_at = datetime.now(UTC)
    not_measured = _not_measured(model is not None)
    arguments.out.mkdir(parents=True, exist_ok=True)
    (arguments.out / "report.md").write_text(
        report.render_markdown(summaries, not_measured=not_measured, generated_at=generated_at, bare_model=bare_lines),
        encoding="utf-8",
    )
    (arguments.out / "report.json").write_text(
        report.render_json(runs, summaries, not_measured=not_measured, generated_at=generated_at, bare_model=bare_json),
        encoding="utf-8",
    )
    print(f"Report: {arguments.out / 'report.md'}")


if __name__ == "__main__":
    asyncio.run(main())
