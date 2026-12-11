"""Reactions in the feed: "interesting" or "not mine". They feed goal suggestions for a person without a goal."""

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from tnavigator.modules.catalog import interface as catalog
from tnavigator.modules.profile.domain.records import OpportunityNotFoundError
from tnavigator.modules.profile.domain.values import Reaction
from tnavigator.modules.profile.infrastructure import repository


async def react(session: AsyncSession, user_id: uuid.UUID, opportunity_id: uuid.UUID, reaction: Reaction) -> None:
    """One reaction per opportunity: reacting again changes it."""
    if not await catalog.get_opportunities(session, [opportunity_id]):
        raise OpportunityNotFoundError
    await repository.save_feed_reaction(session, user_id, opportunity_id, reaction)


async def withdraw(session: AsyncSession, user_id: uuid.UUID, opportunity_id: uuid.UUID) -> None:
    await repository.delete_feed_reaction(session, user_id, opportunity_id)
