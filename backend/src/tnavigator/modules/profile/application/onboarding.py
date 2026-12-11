"""Saving and editing onboarding answers."""

import uuid
from dataclasses import asdict, replace
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from tnavigator.modules.profile.application import events
from tnavigator.modules.profile.domain.entities import Profile
from tnavigator.modules.profile.domain.onboarding import (
    PLAN_RELEVANT_FIELDS,
    OnboardingAnswers,
    ProfileNotFoundError,
    validated,
)
from tnavigator.modules.profile.infrastructure import repository
from tnavigator.modules.profile.infrastructure.models import ProfileModel

EVENT_TIME_CHANGED = "time_changed"
EVENT_PROFILE_CHANGED = "profile_changed"


def _answers_of(row: ProfileModel) -> OnboardingAnswers:
    profile = repository.to_profile(row)
    return OnboardingAnswers(
        track=profile.track,
        grade=profile.grade,
        region=profile.region,
        hours_per_week=profile.hours_per_week,
        paid_prep=profile.paid_prep,
        paid_tuition=profile.paid_tuition,
        prep_budget_monthly=profile.prep_budget_monthly,
        format=profile.format,
    )


async def save_answers(session: AsyncSession, user_id: uuid.UUID, answers: OnboardingAnswers) -> Profile:
    """Stores the answers given before registration, or replaces the stored ones."""
    answers = validated(answers)
    row = await repository.get_profile_row(session, user_id)
    if row is None:
        row = ProfileModel(user_id=user_id, **asdict(answers))
        session.add(row)
        await session.flush()
        return repository.to_profile(row)
    return await _apply(session, row, answers)


async def edit_answers(session: AsyncSession, user_id: uuid.UUID, changes: dict[str, Any]) -> Profile:
    """Changes only the given answers. ``changes`` maps field names of ``OnboardingAnswers`` to new values."""
    row = await repository.get_profile_row(session, user_id)
    if row is None:
        raise ProfileNotFoundError
    answers = validated(replace(_answers_of(row), **changes))
    return await _apply(session, row, answers)


async def _apply(session: AsyncSession, row: ProfileModel, answers: OnboardingAnswers) -> Profile:
    before = asdict(_answers_of(row))
    after = asdict(answers)
    changed = {name for name in after if after[name] != before[name]}
    for name in changed:
        setattr(row, name, after[name])
    await session.flush()

    if "hours_per_week" in changed:
        await events.report(
            session,
            EVENT_TIME_CHANGED,
            row.user_id,
            {"hours_per_week": {"old": before["hours_per_week"], "new": after["hours_per_week"]}},
        )
    relevant = sorted(changed.intersection(PLAN_RELEVANT_FIELDS))
    if relevant:
        await events.report(
            session,
            EVENT_PROFILE_CHANGED,
            row.user_id,
            {"changed": {name: {"old": before[name], "new": after[name]} for name in relevant}},
        )
    return repository.to_profile(row)
