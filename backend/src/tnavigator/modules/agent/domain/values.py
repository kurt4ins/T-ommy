"""Closed lists of values used by the agent module."""

from enum import StrEnum


class RunTrigger(StrEnum):
    BUILD = "build"
    REPLAN = "replan"
    CHAT = "chat"
    SUGGEST_GOALS = "suggest_goals"


class ChatRole(StrEnum):
    USER = "user"
    ASSISTANT = "assistant"
