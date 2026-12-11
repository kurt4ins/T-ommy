"""Fills the catalog with the sources list and the hand-verified data set. Run with `make seed`, or inside Docker:
`docker compose run --rm api python -m tnavigator.modules.catalog.infrastructure.seed_cli`.

Safe to repeat: existing rows are left as they are.
"""

import asyncio

from tnavigator.db import get_engine, session_scope
from tnavigator.modules.catalog.application.seed import seed_catalog


async def main() -> None:
    async with session_scope() as session:
        added = await seed_catalog(session)
    await get_engine().dispose()
    print("Added: " + ", ".join(f"{name} {count}" for name, count in added.items()))  # noqa: T201


if __name__ == "__main__":
    asyncio.run(main())
