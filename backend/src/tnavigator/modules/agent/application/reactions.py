"""How many reactions in the feed a person needs before goals are suggested."""

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from tnavigator.config import get_settings
from tnavigator.modules.agent.application import clock
from tnavigator.modules.catalog import interface as catalog
from tnavigator.modules.profile import interface as profile


async def threshold(session: AsyncSession, user_id: uuid.UUID) -> int:
    """The setting, lowered to the number of cards this person can react to at all, but at least one.

    A thin catalog may show a person fewer cards than the setting asks for: the cards they have
    reacted to plus the cards left in their feed is all they will ever be able to mark.
    """
    wanted = get_settings().agent_suggest_min_reactions
    given = await profile.get_feed_reactions(session, user_id)
    if len(given) >= wanted:
        return wanted
    person = await profile.get_profile(session, user_id)
    left = await catalog.get_feed(
        session,
        track=person.track.value if person else None,
        grade=person.grade if person else None,
        free_only=bool(person and not person.paid_prep),
        format=person.format.value if person else None,
        exclude_ids=list(given),
        today=clock.today(),
        limit=wanted - len(given),
    )
    return max(1, min(wanted, len(given) + len(left)))


async def needed(session: AsyncSession, user_id: uuid.UUID) -> int:
    """How many more reactions are needed. Zero when goals can be suggested."""
    given = len(await profile.get_feed_reactions(session, user_id))
    return max(0, await threshold(session, user_id) - given)
