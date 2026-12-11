"""The language model as the agent sees it. The real one talks to an OpenAI-compatible API, tests script one."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Protocol


@dataclass(frozen=True, slots=True)
class ToolSpec:
    """A tool as it is described to the model: ``parameters`` is a JSON Schema object."""

    name: str
    description: str
    parameters: dict[str, Any]


@dataclass(frozen=True, slots=True)
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any]


@dataclass(frozen=True, slots=True)
class ModelReply:
    content: str | None
    tool_calls: tuple[ToolCall, ...] = ()
    tokens_in: int = 0
    tokens_out: int = 0


class ModelUnavailableError(Exception):
    """The model did not answer: no key, a network error, a refusal of the API."""


class ChatModel(Protocol):
    name: str

    async def complete(self, messages: Sequence[dict[str, Any]], tools: Sequence[ToolSpec]) -> ModelReply:
        """One call of the chat completions API. ``messages`` are in the OpenAI format.

        Raises ``ModelUnavailableError`` when there is no answer.
        """
        ...
