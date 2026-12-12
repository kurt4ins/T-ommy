"""Closed lists of values used by the agent module."""

from enum import StrEnum


class RunTrigger(StrEnum):
    BUILD = "build"
    REPLAN = "replan"
    CHAT = "chat"
    SUGGEST_GOALS = "suggest_goals"


USER_TRIGGERS = frozenset({RunTrigger.BUILD, RunTrigger.CHAT, RunTrigger.SUGGEST_GOALS})
"""Runs a person starts themselves. Their number is limited; a rebuild after an event is started by the system."""


class ChatRole(StrEnum):
    USER = "user"
    ASSISTANT = "assistant"


class RunStatus(StrEnum):
    """``agent_runs.status``. The column is plain text without a CHECK."""

    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    # The ceiling on model calls, tokens or time was hit. Nothing unchecked is given out.
    LIMIT_EXCEEDED = "limit_exceeded"


ACTIVE_STATUSES = frozenset({RunStatus.QUEUED, RunStatus.RUNNING})


class Stage(StrEnum):
    """The fixed stages of the graph, in the order the dialog panel shows them."""

    UNDERSTAND = "understand"
    SEARCH = "search"
    CHECK = "check"
    ASSEMBLE = "assemble"
    COMPARE = "compare"
    EXPLAIN = "explain"


# Rows of ``agent_run_steps`` that are not a stage of the graph.
STEP_INPUT = "input"
STEP_RESULT = "result"

# ``agent_run_steps.tool`` of rows that are not a tool call.
TOOL_MODEL = "model"
TOOL_GROUNDING = "grounding_check"


class Intent(StrEnum):
    """What a message in the dialog panel is about."""

    WHY = "why"
    NEWS = "news"
    CHANGE = "change"
    CLARIFY = "clarify"
    OFF_TOPIC = "off_topic"


class FailureCode(StrEnum):
    """Why a run ended without a result. Stored in ``agent_runs.error``."""

    MODEL_UNAVAILABLE = "model_unavailable"
    LIMIT_EXCEEDED = "limit_exceeded"
    PLAN_INVALID = "plan_invalid"
    PROFILE_REQUIRED = "profile_required"
    GOAL_REQUIRED = "goal_required"
    GOAL_UNREACHABLE = "goal_unreachable"
    NOTHING_TO_EXPLAIN = "nothing_to_explain"
    NO_SUGGESTIONS = "no_suggestions"
    UNGROUNDED_ANSWER = "ungrounded_answer"
    BAD_REPLY = "bad_reply"
    WORKER_LOST = "worker_lost"
    INTERNAL = "internal"
