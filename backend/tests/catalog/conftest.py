"""The catalog's neighbours.

The catalog calls the profile module (skills dictionary, answers of onboarding) and the accompaniment
module (events). Here they are replaced with small stand-ins so the catalog is tested on its own.
"""

import uuid
from dataclasses import dataclass, field
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from tnavigator.modules.accompaniment import interface as accompaniment
from tnavigator.modules.profile import interface as profile


@dataclass
class Neighbours:
    events: list[dict[str, Any]] = field(default_factory=list)
    """Every call of ``accompaniment.record_event``, as keyword arguments."""
    answers: profile.Profile | None = None
    reactions: dict[uuid.UUID, Any] = field(default_factory=dict)


@pytest.fixture(autouse=True)
def neighbours(monkeypatch: pytest.MonkeyPatch) -> Neighbours:
    state = Neighbours()

    async def ensure_skill(session: AsyncSession, *, code: str, name: str, domain: str) -> uuid.UUID:
        skill_id: uuid.UUID = (
            await session.execute(
                text(
                    "INSERT INTO skills (code, name, domain) VALUES (:code, :name, :domain) "
                    "ON CONFLICT (code) DO UPDATE SET code = EXCLUDED.code RETURNING id"
                ),
                {"code": code, "name": name, "domain": domain},
            )
        ).scalar_one()
        return skill_id

    async def record_event(session: AsyncSession, **event: Any) -> uuid.UUID:
        state.events.append(event)
        return uuid.uuid4()

    async def get_profile(session: AsyncSession, user_id: uuid.UUID) -> profile.Profile | None:
        return state.answers

    async def get_feed_reactions(session: AsyncSession, user_id: uuid.UUID) -> dict[uuid.UUID, Any]:
        return state.reactions

    monkeypatch.setattr(profile, "ensure_skill", ensure_skill)
    monkeypatch.setattr(profile, "get_profile", get_profile)
    monkeypatch.setattr(profile, "get_feed_reactions", get_feed_reactions)
    monkeypatch.setattr(accompaniment, "record_event", record_event)
    return state
