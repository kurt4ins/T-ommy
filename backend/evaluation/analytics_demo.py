"""``make analytics-demo``: fills PostHog with demo events by playing the synthetic set through the application.

Nothing is invented by hand. The synthetic people of ``evaluation/dataset`` register, get routes, choose one,
mark steps, and the events of the set happen to them, all through the real HTTP API and the real worker code,
exactly as in ``make eval``. Every event the backend sends on the way goes to PostHog with:

- ``is_demo = true`` on the event and on the person, so the demo can be filtered out of real numbers;
- a timestamp moved into the last weeks: each person gets their own day, and the order and the gaps
  between their events stay as they were, so funnels and trends have something to show over time.

``route_viewed`` is the only event the frontend sends; here it is sent when a person gets routes, the moment
the strategies screen would show them.

Needs PostgreSQL (``make infra``) and ``TNAV_POSTHOG_API_KEY`` (in ``.env`` or the environment).
Runs against its own database, like ``make eval``.
"""

import argparse
import asyncio
import logging
import os
from pathlib import Path
from typing import Any

ENV_FILE = Path(__file__).resolve().parent.parent.parent / ".env"


def _read_dotenv(path: Path) -> None:
    """``TNAV_POSTHOG_*`` from the repository's ``.env``, unless they are set already."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        name, _, value = line.partition("=")
        if name.strip().startswith("TNAV_POSTHOG_") and value.strip():
            os.environ.setdefault(name.strip(), value.strip().strip("\"'"))


_read_dotenv(ENV_FILE)
# The same database and settings as ``make eval``: set before the application is imported.
os.environ["TNAV_ENVIRONMENT"] = "test"
os.environ["TNAV_DATABASE_URL"] = os.environ.get(
    "TNAV_EVAL_DATABASE_URL", "postgresql+asyncpg://tnav:tnav@localhost:5432/tnavigator_eval"
)
os.environ.setdefault("TNAV_JWT_SECRET", "evaluation-secret-not-used-anywhere-else")

from evaluation import runner  # noqa: E402
from evaluation.__main__ import ensure_database  # noqa: E402
from evaluation.dataset import CatalogMode, load_events, load_people  # noqa: E402
from evaluation.demo_sink import DemoSink  # noqa: E402
from evaluation.world import Person  # noqa: E402
from tnavigator import analytics  # noqa: E402
from tnavigator.config import get_settings  # noqa: E402

DEFAULT_DAYS = 28


def _with_route_viewed(first_routes: Any) -> Any:
    """``route_viewed`` the way the frontend sends it when the strategies screen shows routes."""

    async def wrapped(person: Person) -> tuple[dict[str, Any], dict[str, Any]]:
        goal, proposals = await first_routes(person)
        if proposals["versions"]:
            analytics.capture(
                person.user_id,
                "route_viewed",
                {"screen": "strategies", "routes_count": len(proposals["versions"]), "by_agent": False},
            )
        return goal, proposals

    return wrapped


async def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m evaluation.analytics_demo", description=__doc__)
    parser.add_argument("--mode", choices=[m.value for m in CatalogMode], default=CatalogMode.EXTENDED.value)
    parser.add_argument("--days", type=int, default=DEFAULT_DAYS, help="Spread the demo people over this many days")
    parser.add_argument("--seed", type=int, default=1, help="Another seed puts the people on other days")
    parser.add_argument("--dry-run", action="store_true", help="Play the set and count the events, send nothing")
    arguments = parser.parse_args()

    settings = get_settings()
    if not settings.posthog_api_key and not arguments.dry_run:
        raise SystemExit("TNAV_POSTHOG_API_KEY is not set: there is nowhere to send the demo events")
    logging.disable(logging.WARNING)
    await ensure_database(settings.database_url)

    key = None if arguments.dry_run else settings.posthog_api_key
    sink = DemoSink(key, settings.posthog_host, days=arguments.days, seed=arguments.seed)
    analytics.use_sink(sink)
    runner.first_routes = _with_route_viewed(runner.first_routes)
    mode = CatalogMode(arguments.mode)
    people, events = load_people(), load_events()
    print(f"[{mode.value}] {len(people)} people, {len(events)} events -> {settings.posthog_host}", flush=True)
    try:
        await runner.run(mode, people, events, progress=lambda line: print(f"  {line}", flush=True))
    finally:
        sink.shutdown()
        analytics.reset()
    for event, count in sorted(sink.sent.items()):
        print(f"  {event}: {count}")
    verb = "Counted (dry run)" if key is None else "Sent"
    print(f"{verb} {sum(sink.sent.values())} demo events. In PostHog filter them out with is_demo != true.")


if __name__ == "__main__":
    asyncio.run(main())
