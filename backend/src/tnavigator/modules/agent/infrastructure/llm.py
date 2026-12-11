"""The language model behind an OpenAI-compatible chat completions API."""

import json
from collections.abc import Sequence
from typing import Any

import httpx2
from openai import APIStatusError, AsyncOpenAI, OpenAIError

from tnavigator.config import Settings
from tnavigator.modules.agent.application.ports import ModelReply, ModelUnavailableError, ToolCall, ToolSpec


def _arguments(raw: str | None) -> dict[str, Any]:
    """Arguments of a tool call. Something that is not a JSON object reaches the tool as no arguments at all."""
    try:
        parsed = json.loads(raw or "{}")
    except ValueError:
        return {}
    return parsed if isinstance(parsed, dict) else {}


class OpenAIChatModel:
    """``ChatModel`` over ``/chat/completions`` with tool calling."""

    def __init__(
        self,
        *,
        base_url: str | None,
        api_key: str,
        model: str,
        timeout_seconds: float,
        http_client: httpx2.AsyncClient | None = None,
    ) -> None:
        self._client = AsyncOpenAI(
            base_url=base_url, api_key=api_key, timeout=timeout_seconds, max_retries=1, http_client=http_client
        )
        self.name = model

    @classmethod
    def from_settings(cls, settings: Settings) -> "OpenAIChatModel | None":
        """``None`` when the model is not configured: a run then ends at once with "model unavailable"."""
        if not settings.llm_api_key or not settings.llm_model:
            return None
        return cls(
            base_url=settings.llm_base_url or None,
            api_key=settings.llm_api_key,
            model=settings.llm_model,
            timeout_seconds=settings.llm_timeout_seconds,
        )

    async def aclose(self) -> None:
        await self._client.close()

    async def complete(self, messages: Sequence[dict[str, Any]], tools: Sequence[ToolSpec]) -> ModelReply:
        request: dict[str, Any] = {"model": self.name, "messages": list(messages)}
        if tools:
            request["tools"] = [
                {
                    "type": "function",
                    "function": {"name": t.name, "description": t.description, "parameters": t.parameters},
                }
                for t in tools
            ]
        try:
            completion = await self._client.chat.completions.create(**request)
        except APIStatusError as error:
            # The status tells a wrong key (401) from a malformed request (400) or an overload (429).
            # The API's own text is left out: it may repeat parts of the request.
            raise ModelUnavailableError(
                f"the model did not answer: {error.__class__.__name__} {error.status_code}"
            ) from error
        except OpenAIError as error:
            raise ModelUnavailableError(f"the model did not answer: {error.__class__.__name__}") from error
        if not completion.choices:
            raise ModelUnavailableError("the model returned no choices")
        message = completion.choices[0].message
        calls = tuple(
            ToolCall(id=call.id, name=call.function.name, arguments=_arguments(call.function.arguments))
            for call in message.tool_calls or ()
            if call.type == "function"
        )
        usage = completion.usage
        return ModelReply(
            content=message.content,
            tool_calls=calls,
            tokens_in=usage.prompt_tokens if usage else 0,
            tokens_out=usage.completion_tokens if usage else 0,
        )
