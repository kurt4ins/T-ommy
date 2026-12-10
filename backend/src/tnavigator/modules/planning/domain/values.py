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
