"""Goals for a person who has not chosen one: suggested from reactions in the feed, or an exploration route."""

import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from tnavigator.config import get_settings
from tnavigator.modules.agent.application.runs import RunView, start_run, view_run
from tnavigator.modules.agent.domain.errors import NotEnoughReactionsError
from tnavigator.modules.agent.domain.values import RunStatus, RunTrigger
from tnavigator.modules.agent.infrastructure import repository
from tnavigator.modules.planning import interface as planning
from tnavigator.modules.profile import interface as profile

EXPLORATION_TITLE = "Попробовать разные направления"


@dataclass(frozen=True, slots=True)
class Suggestions:
    goals: tuple[dict[str, Any], ...]
    """From the latest run that succeeded. Empty until there is one."""
    reactions_needed: int
    """How many more reactions in the feed are needed before goals can be suggested."""
    run: RunView | None
    """The latest run that suggests goals, whatever its state."""


async def reactions_needed(session: AsyncSession, user_id: uuid.UUID) -> int:
    given = len(await profile.get_feed_reactions(session, user_id))
    return max(0, get_settings().agent_suggest_min_reactions - given)


async def suggestions(session: AsyncSession, user_id: uuid.UUID) -> Suggestions:
    latest = await repository.latest_run(session, user_id, RunTrigger.SUGGEST_GOALS)
    succeeded = await repository.latest_run(session, user_id, RunTrigger.SUGGEST_GOALS, status=RunStatus.SUCCEEDED)
    result = await repository.result_of(session, succeeded.id) if succeeded else None
    return Suggestions(
        goals=tuple((result or {}).get("suggested_goals") or ()),
        reactions_needed=await reactions_needed(session, user_id),
        run=await view_run(session, latest) if latest else None,
    )


async def start_suggesting(session: AsyncSession, user_id: uuid.UUID) -> uuid.UUID:
    needed = await reactions_needed(session, user_id)
    if needed:
        raise NotEnoughReactionsError(f"Отметь ещё {needed} в ленте, и я предложу цели")
    return (await start_run(session, user_id=user_id, trigger=RunTrigger.SUGGEST_GOALS)).id


async def start_exploration(session: AsyncSession, user_id: uuid.UUID) -> uuid.UUID:
    """The person has not chosen a goal: an exploration goal is created and a route of easy steps is built for it."""
    goal = await planning.get_active_goal(session, user_id)
    if goal is None:
        goal = await planning.create_goal(session, user_id, type=planning.GoalType.EXPLORATION, title=EXPLORATION_TITLE)
    elif goal.type is not planning.GoalType.EXPLORATION:
        raise planning.GoalExistsError
    return (await start_run(session, user_id=user_id, trigger=RunTrigger.BUILD, goal_id=goal.id)).id
