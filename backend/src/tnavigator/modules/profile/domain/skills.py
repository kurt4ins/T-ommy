"""How a person's skill levels follow from what they did. Nobody rates themselves: levels are derived."""

from dataclasses import dataclass

from tnavigator.errors import InvalidInputError, NotFoundError
from tnavigator.modules.profile.domain.values import MAX_SKILL_LEVEL, MIN_SKILL_LEVEL, AchievementResult, SkillSource

# A step that took much more or much less time than estimated says as much as the tap does.
SLOW_RATIO = 1.5
FAST_RATIO = 0.5

FEEDBACK_EASY = "easy"
FEEDBACK_OK = "ok"
FEEDBACK_HARD = "hard"

_RESULT_RANK = {
    AchievementResult.PARTICIPANT: 0,
    AchievementResult.SCORE: 0,
    AchievementResult.PRIZE_WINNER: 1,
    AchievementResult.WINNER: 2,
}
# The catalog names the condition of an outcome with these codes (its OutcomeCondition).
_CONDITION_RANK = {"participation": 0, "prize_winner": 1, "winner": 2}


class InvalidSkillLevelError(InvalidInputError):
    code = "invalid_skill_level"
    detail = f"Уровень навыка должен быть от {MIN_SKILL_LEVEL} до {MAX_SKILL_LEVEL}"


class InvalidFeedbackError(InvalidInputError):
    code = "invalid_feedback"
    detail = "Выбери «легко», «нормально» или «тяжело»"


class SkillNotFoundError(NotFoundError):
    code = "skill_not_found"
    detail = "Такого навыка нет в справочнике"


@dataclass(frozen=True, slots=True)
class SkillRecord:
    """What is known about one skill of a person, and where from."""

    level: int
    source: SkillSource
    source_ref: str | None


def check_level(level: int) -> int:
    if not MIN_SKILL_LEVEL <= level <= MAX_SKILL_LEVEL:
        raise InvalidSkillLevelError
    return level


def condition_met(condition: str | None, result: AchievementResult) -> bool:
    """An outcome "for prize winners" applies to a prize winner and to a winner, not to a participant."""
    if condition is None:
        return True
    required = _CONDITION_RANK.get(condition)
    if required is None:
        return False
    return _RESULT_RANK[result] >= required


def gained(current: SkillRecord | None, level: int, source: SkillSource, source_ref: str) -> SkillRecord | None:
    """The record after an achievement or a step gave ``level``, or ``None`` when nothing changes.

    Evidence only raises a level: a weaker result never erases a stronger one.
    """
    check_level(level)
    if current is not None and current.level >= level:
        return None
    return SkillRecord(level=level, source=source, source_ref=source_ref)


def answered(current: SkillRecord | None, *, min_level: int, has: bool) -> SkillRecord | None:
    """The record after a yes/no answer to "can you do this at ``min_level``?", or ``None`` when nothing changes.

    "Yes" raises the level to the asked one. "No" caps it just below: the person's own word
    outweighs what was derived, and an unknown skill becomes a known zero so it is not asked again.
    """
    check_level(min_level)
    if has:
        level = max(current.level, min_level) if current else min_level
    else:
        level = min(current.level, min_level - 1) if current else MIN_SKILL_LEVEL
        level = max(level, MIN_SKILL_LEVEL)
    if current is not None and current.level == level:
        return None
    return SkillRecord(level=level, source=SkillSource.ANSWER, source_ref=None)


def feedback_delta(feedback: str, *, actual_hours: int | None = None, planned_hours: int | None = None) -> int:
    """-1, 0 or +1 levels. The tap decides; with "ok" the time spent against the estimate does."""
    if feedback == FEEDBACK_EASY:
        return 1
    if feedback == FEEDBACK_HARD:
        return -1
    if feedback != FEEDBACK_OK:
        raise InvalidFeedbackError
    if actual_hours is None or not planned_hours or actual_hours < 0:
        return 0
    ratio = actual_hours / planned_hours
    if ratio >= SLOW_RATIO:
        return -1
    if ratio <= FAST_RATIO:
        return 1
    return 0


def step_ref(step_id: object) -> str:
    return str(step_id)


def feedback_ref(step_id: object, base_level: int) -> str:
    """Keeps the level the step gave, so that changing the feedback later re-adjusts from the same base."""
    return f"{step_id}:{base_level}"


def base_level_of(record: SkillRecord, step_id: object) -> int | None:
    """The level the step originally gave, if this record came from that step (directly or through feedback)."""
    if record.source is SkillSource.STEP and record.source_ref == step_ref(step_id):
        return record.level
    if record.source is SkillSource.FEEDBACK and record.source_ref:
        ref_step, _, base = record.source_ref.partition(":")
        if ref_step == step_ref(step_id) and base.isdigit():
            return int(base)
    return None


def adjusted(record: SkillRecord, step_id: object, delta: int) -> SkillRecord | None:
    """The record after feedback on the step, or ``None`` when the record did not come from that step."""
    base = base_level_of(record, step_id)
    if base is None:
        return None
    level = min(max(base + delta, MIN_SKILL_LEVEL), MAX_SKILL_LEVEL)
    if delta == 0:
        return SkillRecord(level=base, source=SkillSource.STEP, source_ref=step_ref(step_id))
    return SkillRecord(level=level, source=SkillSource.FEEDBACK, source_ref=feedback_ref(step_id, base))
