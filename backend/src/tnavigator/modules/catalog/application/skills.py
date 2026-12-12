"""The catalog's closed skill vocabulary, mapped to the skills dictionary owned by the profile module."""

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from tnavigator.modules.catalog.domain.values import SKILL_DOMAIN, SKILL_VOCABULARY
from tnavigator.modules.profile import interface as profile

_CACHE_KEY = "catalog_skill_ids"


async def skill_ids(session: AsyncSession) -> dict[str, uuid.UUID]:
    """Code -> id for every skill of the vocabulary, adding missing ones to the dictionary.

    Remembered for the lifetime of the session.
    """
    cached: dict[str, uuid.UUID] | None = session.info.get(_CACHE_KEY)
    if cached is None:
        cached = {
            code: await profile.ensure_skill(session, code=code, name=name, domain=SKILL_DOMAIN)
            for code, name in SKILL_VOCABULARY.items()
        }
        session.info[_CACHE_KEY] = cached
    return cached


async def skill_codes(session: AsyncSession) -> dict[uuid.UUID, str]:
    return {skill_id: code for code, skill_id in (await skill_ids(session)).items()}
