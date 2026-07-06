"""OpenAICompatAdapter unit tests against mocked HTTP - no real API calls."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

import httpx
import pytest
from openai import AsyncOpenAI

from assistant.llm.adapters.openai_compat import OpenAICompatAdapter
from assistant.llm.errors import ProviderError
from assistant.llm.types import ChatMessage, ToolCall, ToolSpec

MODEL = "gpt-4o"


def make_adapter(
    handler: Callable[[httpx.Request], httpx.Response], *, name: str = "openai"
) -> OpenAICompatAdapter:
    http_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    client = AsyncOpenAI(api_key="test-key", http_client=http_client, max_retries=0)
    return OpenAICompatAdapter(name=name, model=MODEL, client=client)


def completion_response(
    *, message: dict[str, Any], finish_reason: str = "stop"
) -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "id": "chatcmpl-test",
            "object": "chat.completion",
            "created": 1,
            "model": MODEL,
            "choices": [{"index": 0, "message": message, "finish_reason": finish_reason}],
            "usage": {"prompt_tokens": 7, "completion_tokens": 3, "total_tokens": 10},
        },
    )


def chunk(payload: dict[str, Any]) -> str:
    base = {"id": "chatcmpl-test", "object": "chat.completion.chunk", "created": 1, "model": MODEL}
    return f"data: {json.dumps(base | payload)}\n\n"


async def test_generate_normalizes_response_and_request() -> None:
    captured: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["path"] = request.url.path
        captured["body"] = json.loads(request.content)
        return completion_response(message={"role": "assistant", "content": "Hi there"})

    adapter = make_adapter(handler)
    result = await adapter.generate(
        [ChatMessage.system("Be brief."), ChatMessage.user("Hi")]
    )

    assert result.message.content == "Hi there"
    assert result.finish_reason == "stop"
    assert result.provider == "openai"
    assert result.usage.input_tokens == 7
    assert result.usage.output_tokens == 3

    body = captured["body"]
    assert captured["path"] == "/v1/chat/completions"
    assert body["model"] == MODEL
    assert body["messages"] == [
        {"role": "system", "content": "Be brief."},
        {"role": "user", "content": "Hi"},
    ]


async def test_generate_parses_tool_calls() -> None:
    captured: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["body"] = json.loads(request.content)
        return completion_response(
            message={
                "role": "assistant",
                "content": None,
                "tool_calls": [
                    {
                        "id": "call_1",
                        "type": "function",
                        "function": {
                            "name": "get_time",
                            "arguments": '{"timezone": "UTC"}',
                        },
                    }
                ],
            },
            finish_reason="tool_calls",
        )

    tool = ToolSpec(
        name="get_time",
        description="Get the current time.",
        parameters={"type": "object", "properties": {"timezone": {"type": "string"}}},
    )
    adapter = make_adapter(handler)
    result = await adapter.generate([ChatMessage.user("What time is it?")], tools=[tool])

    assert result.finish_reason == "tool_calls"
    assert result.message.tool_calls == (
        ToolCall(id="call_1", name="get_time", arguments={"timezone": "UTC"}),
    )
    sent_tool = captured["body"]["tools"][0]
    assert sent_tool == {
        "type": "function",
        "function": {
            "name": "get_time",
            "description": "Get the current time.",
            "parameters": {"type": "object", "properties": {"timezone": {"type": "string"}}},
        },
    }


async def test_malformed_tool_arguments_raise_provider_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return completion_response(
            message={
                "role": "assistant",
                "content": None,
                "tool_calls": [
                    {
                        "id": "call_1",
                        "type": "function",
                        "function": {"name": "get_time", "arguments": "{not json"},
                    }
                ],
            },
            finish_reason="tool_calls",
        )

    adapter = make_adapter(handler)
    with pytest.raises(ProviderError, match="malformed tool-call arguments"):
        await adapter.generate([ChatMessage.user("Hi")])


async def test_stream_yields_deltas_assembles_tools_and_usage() -> None:
    captured: dict[str, Any] = {}
    body = (
        chunk(
            {
                "choices": [
                    {
                        "index": 0,
                        "delta": {"role": "assistant", "content": "Hi"},
                        "finish_reason": None,
                    }
                ]
            }
        )
        + chunk(
            {
                "choices": [
                    {"index": 0, "delta": {"content": " there"}, "finish_reason": None}
                ]
            }
        )
        + chunk(
            {
                "choices": [
                    {
                        "index": 0,
                        "delta": {
                            "tool_calls": [
                                {
                                    "index": 0,
                                    "id": "call_1",
                                    "type": "function",
                                    "function": {"name": "get_time", "arguments": '{"tim'},
                                }
                            ]
                        },
                        "finish_reason": None,
                    }
                ]
            }
        )
        + chunk(
            {
                "choices": [
                    {
                        "index": 0,
                        "delta": {
                            "tool_calls": [
                                {"index": 0, "function": {"arguments": 'ezone": "UTC"}'}}
                            ]
                        },
                        "finish_reason": None,
                    }
                ]
            }
        )
        + chunk({"choices": [{"index": 0, "delta": {}, "finish_reason": "tool_calls"}]})
        + chunk(
            {
                "choices": [],
                "usage": {"prompt_tokens": 7, "completion_tokens": 3, "total_tokens": 10},
            }
        )
        + "data: [DONE]\n\n"
    )

    def handler(request: httpx.Request) -> httpx.Response:
        captured["body"] = json.loads(request.content)
        return httpx.Response(
            200, headers={"content-type": "text/event-stream"}, content=body.encode()
        )

    adapter = make_adapter(handler)
    texts: list[str] = []
    final = None
    async for piece in adapter.stream([ChatMessage.user("Hi")]):
        if piece.text:
            texts.append(piece.text)
        if piece.result is not None:
            final = piece.result

    assert captured["body"]["stream"] is True
    assert captured["body"]["stream_options"] == {"include_usage": True}
    assert "".join(texts) == "Hi there"
    assert final is not None
    assert final.message.content == "Hi there"
    # Fragmented tool-call arguments must be reassembled and parsed.
    assert final.message.tool_calls == (
        ToolCall(id="call_1", name="get_time", arguments={"timezone": "UTC"}),
    )
    assert final.finish_reason == "tool_calls"
    assert final.usage.input_tokens == 7
    assert final.usage.output_tokens == 3


@pytest.mark.parametrize(
    ("status", "expected_retryable"),
    [(429, True), (503, True), (401, False)],
)
async def test_http_errors_become_provider_errors(status: int, expected_retryable: bool) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            status, json={"error": {"message": "nope", "type": "api_error"}}
        )

    adapter = make_adapter(handler, name="groq")
    with pytest.raises(ProviderError) as excinfo:
        await adapter.generate([ChatMessage.user("Hi")])

    assert excinfo.value.provider == "groq"
    assert excinfo.value.status_code == status
    assert excinfo.value.retryable is expected_retryable
