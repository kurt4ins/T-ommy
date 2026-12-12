"""Loads or takes away the synthetic demo set of the catalog. Run with `make demo` / `make demo-remove`,
or inside Docker: `docker compose run --rm api python -m tnavigator.modules.catalog.infrastructure.demo_cli [--remove]`.

Every record of the set is invented for showing the product. Load the hand-verified data first (`make seed`).
"""

import argparse
import asyncio

from tnavigator import models  # noqa: F401  (every table must be known before events are written)
from tnavigator.db import get_engine, session_scope
from tnavigator.modules.catalog.application.demo import load_demo, remove_demo


async def main(*, remove: bool) -> None:
    async with session_scope() as session:
        counts = await remove_demo(session) if remove else await load_demo(session)
    await get_engine().dispose()
    verb = "Archived" if remove else "Added or restored"
    print(f"{verb}: " + ", ".join(f"{name} {count}" for name, count in counts.items()))  # noqa: T201


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--remove", action="store_true", help="archive every record of the demo set")
    asyncio.run(main(remove=parser.parse_args().remove))
