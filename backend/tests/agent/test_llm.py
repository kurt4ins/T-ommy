"""The client of an OpenAI-compatible model, against a fake HTTP server."""

import json
from typing import Any

import httpx2
import pytest

from tnavigator.config import Settings
from tnavigator.modules.agent.application.ports import ModelUnavailableError, ToolCall, ToolSpec
from tnavigator.modules.agent.infrastructure.llm import OpenAIChatModel

TOOL = ToolSpec(
    name="get_profile",
    description="Профиль человека",
    parameters={"type": "object", "properties": {}, "additionalProperties": False},
)


def model_over(handler: Any) -> OpenAIChatModel:
    return OpenAIChatModel(
        base_url="https://llm.example/v1",
        api_key="secret",
        model="some-model",
        timeout_seconds=5,
        http_client=httpx2.AsyncClient(transport=httpx2.MockTransport(handler)),
    )


def completion(message: dict[str, Any], usage: dict[str, int] | None = None) -> dict[str, Any]:
    body: dict[str, Any] = {
        "id": "chatcmpl-1",
        "object": "chat.completion",
        "created": 0,
        "model": "some-model",
        "choices": [{"index": 0, "finish_reason": "stop", "message": {"role": "assistant", **message}}],
    }
    if usage is not None:
        body["usage"] = usage
    return body


async def test_request_carries_the_model_messages_and_tools_and_the_reply_is_read() -> None:
    seen: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        return httpx2.Response(
            200,
            json=completion({"content": "Готово"}, {"prompt_tokens": 120, "completion_tokens": 7, "total_tokens": 127}),
        )

    model = model_over(handler)
    reply = await model.complete([{"role": "user", "content": "Привет"}], [TOOL])
    await model.aclose()

    (request,) = seen
    assert str(request.url) == "https://llm.example/v1/chat/completions"
    assert request.headers["authorization"] == "Bearer secret"
    assert json.loads(request.content) == {
        "model": "some-model",
        "messages": [{"role": "user", "content": "Привет"}],
        "tools": [
            {
                "type": "function",
                "function": {"name": "get_profile", "description": "Профиль человека", "parameters": TOOL.parameters},
            }
        ],
    }
    assert (reply.content, reply.tool_calls, reply.tokens_in, reply.tokens_out) == ("Готово", (), 120, 7)


async def test_without_tools_the_request_has_no_tools_field() -> None:
    bodies: list[dict[str, Any]] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        bodies.append(json.loads(request.content))
        return httpx2.Response(200, json=completion({"content": "{}"}))

    model = model_over(handler)
    reply = await model.complete([{"role": "user", "content": "Ответь JSON"}], [])
    await model.aclose()

    assert "tools" not in bodies[0]
    # A server that does not count tokens is read as zero spent.
    assert (reply.tokens_in, reply.tokens_out) == (0, 0)


async def test_tool_calls_are_read_and_broken_arguments_become_no_arguments() -> None:
    def tool_call(call_id: str, arguments: str) -> dict[str, Any]:
        return {"id": call_id, "type": "function", "function": {"name": "search_opportunities", "arguments": arguments}}

    def handler(_: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(
            200,
            json=completion(
                {
                    "content": None,
                    "tool_calls": [
                        tool_call("a", '{"kinds": ["course"]}'),
                        tool_call("b", "{не json"),
                        tool_call("c", "[1, 2]"),
                        tool_call("d", ""),
                    ],
                }
            ),
        )

    model = model_over(handler)
    reply = await model.complete([{"role": "user", "content": "Найди"}], [TOOL])
    await model.aclose()

    assert reply.content is None
    assert reply.tool_calls == (
        ToolCall(id="a", name="search_opportunities", arguments={"kinds": ["course"]}),
        ToolCall(id="b", name="search_opportunities", arguments={}),
        ToolCall(id="c", name="search_opportunities", arguments={}),
        ToolCall(id="d", name="search_opportunities", arguments={}),
    )


@pytest.mark.parametrize("status", [401, 429, 500])
async def test_refusal_of_the_api_is_the_model_being_unavailable(status: int) -> None:
    attempts = 0

    def handler(_: httpx2.Request) -> httpx2.Response:
        nonlocal attempts
        attempts += 1
        return httpx2.Response(status, json={"error": {"message": "нет", "type": "error"}})

    model = model_over(handler)
    with pytest.raises(ModelUnavailableError) as raised:
        await model.complete([{"role": "user", "content": "Привет"}], [])
    await model.aclose()

    # The key and the text of the server do not leak into the recorded reason.
    assert "secret" not in str(raised.value)
    assert "нет" not in str(raised.value)
    # The status is kept: it tells a wrong key from a malformed request in the log.
    assert str(status) in str(raised.value)
    assert attempts <= 2


async def test_network_error_and_an_empty_answer_are_the_model_being_unavailable() -> None:
    def broken(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ConnectError("no route", request=request)

    def empty(_: httpx2.Request) -> httpx2.Response:
        body = completion({"content": "x"})
        body["choices"] = []
        return httpx2.Response(200, json=body)

    for handler in (broken, empty):
        model = model_over(handler)
        with pytest.raises(ModelUnavailableError):
            await model.complete([{"role": "user", "content": "Привет"}], [])
        await model.aclose()


def test_model_is_built_only_when_the_key_and_the_name_are_set() -> None:
    def settings(**values: Any) -> Settings:
        return Settings(_env_file=None, **values)  # type: ignore[call-arg]

    assert OpenAIChatModel.from_settings(settings(llm_api_key=None, llm_model="m")) is None
    assert OpenAIChatModel.from_settings(settings(llm_api_key="k", llm_model=None)) is None
    assert OpenAIChatModel.from_settings(settings(llm_api_key="", llm_model="")) is None
    built = OpenAIChatModel.from_settings(settings(llm_api_key="k", llm_model="m", llm_base_url=""))
    assert built is not None
    assert built.name == "m"
