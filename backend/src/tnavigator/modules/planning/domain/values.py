"""Closed lists of values used by the planning module."""

from enum import StrEnum


class GoalType(StrEnum):
    UNIVERSITY = "university"
    INTERNSHIP = "internship"
    EXPLORATION = "exploration"


class GoalStatus(StrEnum):
    ACTIVE = "active"
    ACHIEVED = "achieved"
    ARCHIVED = "archived"


class Strategy(StrEnum):
    EXAMS = "exams"
    OLYMPIADS = "olympiads"
    COMBINED = "combined"
    CUSTOM = "custom"


class PlanVersionStatus(StrEnum):
    PROPOSED = "proposed"
    ACCEPTED = "accepted"
    REJECTED = "rejected"
    SUPERSEDED = "superseded"


class Feasibility(StrEnum):
    CONFIRMED = "confirmed"
    # The version relies on a fact not yet confirmed for the current year.
    CONDITIONAL = "conditional"


class StepStatus(StrEnum):
    PLANNED = "planned"
    IN_PROGRESS = "in_progress"
    DONE = "done"
    FAILED = "failed"
    SKIPPED = "skipped"
    NOT_NEEDED = "not_needed"


class StepFeedback(StrEnum):
    EASY = "easy"
    OK = "ok"
    HARD = "hard"


class EdgeReason(StrEnum):
    REQUIREMENT = "requirement"
    NEXT_STAGE = "next_stage"


class VariantStatus(StrEnum):
    """``goal_variants.status``. A removed variant stays in the table so that old versions keep their links."""

    ACTIVE = "active"
    REMOVED = "removed"


FINISHED_STEP_STATUSES = frozenset({StepStatus.DONE, StepStatus.FAILED, StepStatus.SKIPPED, StepStatus.NOT_NEEDED})
"""Steps in these statuses take no time in future weeks and are never rescheduled."""

DEAD_STEP_STATUSES = frozenset({StepStatus.FAILED, StepStatus.SKIPPED, StepStatus.NOT_NEEDED})
"""Steps in these statuses give nothing: their outcomes close no requirement."""


class SkipReason(StrEnum):
    """Why a strategy was not proposed."""

    EMPTY = "empty"
    DUPLICATE = "duplicate"
    INVALID = "invalid"


class RecommendationVerdict(StrEnum):
    """What the check by code says about a proposed route, for the "feasible recommendations" metric."""

    FEASIBLE = "feasible"
    # Passes the check, but the load of a step is unknown or a need of the goal is not covered by any step.
    NEEDS_CLARIFICATION = "needs_clarification"
    # Does not pass the check: never shown to the person.
    INFEASIBLE = "infeasible"


class ReplanResolution(StrEnum):
    AUTO_APPLIED = "auto_applied"
    PROPOSED = "proposed"
    NO_CHANGE = "no_change"
    # The rebuilt plan did not pass the check. Nothing is stored, the accepted version stays.
    INVALID = "invalid"
