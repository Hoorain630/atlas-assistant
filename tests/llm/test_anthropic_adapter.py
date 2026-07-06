"""AnthropicAdapter unit tests against mocked HTTP - no real API calls."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

import httpx
import pytest
from anthropic import AsyncAnthropic

from assistant.llm.adapters.anthropic import AnthropicAdapter
from assistant.llm.errors import ProviderError
from assistant.llm.types import ChatMessage, ToolCall, ToolSpec

MODEL = "claude-opus-4-8"


def make_adapter(handler: Callable[[httpx.Request], httpx.Response]) -> AnthropicAdapter:
    http_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    client = AsyncAnthropic(api_key="test-key", http_client=http_client, max_retries=0)
    return AnthropicAdapter(name="anthropic", model=MODEL, client=client)


def message_response(
    *,
    content: list[dict[str, Any]],
    stop_reason: str = "end_turn",
    input_tokens: int = 10,
    output_tokens: int = 5,
) -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "id": "msg_test",
            "type": "message",
            "role": "assistant",
            "model": MODEL,
            "content": content,
            "stop_reason": stop_reason,
            "stop_sequence": None,
            "usage": {"input_tokens": input_tokens, "output_tokens": output_tokens},
        },
    )


async def test_generate_normalizes_response_and_request() -> None:
    captured: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["path"] = request.url.path
        captured["body"] = json.loads(request.content)
        return message_response(content=[{"type": "text", "text": "Hello!"}])

    adapter = make_adapter(handler)
    result = await adapter.generate(
        [ChatMessage.system("Be brief."), ChatMessage.user("Hi")]
    )

    assert result.message.role == "assistant"
    assert result.message.content == "Hello!"
    assert result.finish_reason == "stop"
    assert result.provider == "anthropic"
    assert result.usage.input_tokens == 10
    assert result.usage.output_tokens == 5

    body = captured["body"]
    assert captured["path"] == "/v1/messages"
    assert body["model"] == MODEL
    assert body["system"] == "Be brief."  # system role lifted out of messages
    assert body["messages"] == [{"role": "user", "content": "Hi"}]


async def test_generate_translates_tool_use() -> None:
    captured: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["body"] = json.loads(request.content)
        return message_response(
            content=[
                {"type": "text", "text": "Checking."},
                {
                    "type": "tool_use",
                    "id": "toolu_1",
                    "name": "get_time",
                    "input": {"timezone": "UTC"},
                },
            ],
            stop_reason="tool_use",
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
        ToolCall(id="toolu_1", name="get_time", arguments={"timezone": "UTC"}),
    )
    # ToolSpec.parameters must be sent as Anthropic's `input_schema`.
    sent_tool = captured["body"]["tools"][0]
    assert sent_tool["name"] == "get_time"
    assert sent_tool["input_schema"]["type"] == "object"


async def test_tool_result_message_becomes_user_tool_result_block() -> None:
    captured: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["body"] = json.loads(request.content)
        return message_response(content=[{"type": "text", "text": "It is noon."}])

    adapter = make_adapter(handler)
    history = [
        ChatMessage.user("What time is it?"),
        ChatMessage.assistant(
            "", tool_calls=(ToolCall(id="toolu_1", name="get_time", arguments={}),)
        ),
        ChatMessage.tool_result("toolu_1", "12:00"),
    ]
    await adapter.generate(history)

    sent = captured["body"]["messages"]
    assert sent[1]["role"] == "assistant"
    assert sent[1]["content"][0]["type"] == "tool_use"
    assert sent[2] == {
        "role": "user",
        "content": [{"type": "tool_result", "tool_use_id": "toolu_1", "content": "12:00"}],
    }


async def test_stream_yields_deltas_then_final_result() -> None:
    events = [
        (
            "message_start",
            {
                "type": "message_start",
                "message": {
                    "id": "msg_test",
                    "type": "message",
                    "role": "assistant",
                    "model": MODEL,
                    "content": [],
                    "stop_reason": None,
                    "stop_sequence": None,
                    "usage": {"input_tokens": 10, "output_tokens": 0},
                },
            },
        ),
        (
            "content_block_start",
            {
                "type": "content_block_start",
                "index": 0,
                "content_block": {"type": "text", "text": ""},
            },
        ),
        (
            "content_block_delta",
            {
                "type": "content_block_delta",
                "index": 0,
                "delta": {"type": "text_delta", "text": "Hel"},
            },
        ),
        (
            "content_block_delta",
            {
                "type": "content_block_delta",
                "index": 0,
                "delta": {"type": "text_delta", "text": "lo"},
            },
        ),
        ("content_block_stop", {"type": "content_block_stop", "index": 0}),
        (
            "message_delta",
            {
                "type": "message_delta",
                "delta": {"stop_reason": "end_turn", "stop_sequence": None},
                "usage": {"output_tokens": 5},
            },
        ),
        ("message_stop", {"type": "message_stop"}),
    ]
    sse = "".join(f"event: {name}\ndata: {json.dumps(data)}\n\n" for name, data in events)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, headers={"content-type": "text/event-stream"}, content=sse.encode()
        )

    adapter = make_adapter(handler)
    texts: list[str] = []
    final = None
    async for chunk in adapter.stream([ChatMessage.user("Hi")]):
        if chunk.text:
            texts.append(chunk.text)
        if chunk.result is not None:
            final = chunk.result

    assert "".join(texts) == "Hello"
    assert final is not None
    assert final.message.content == "Hello"
    assert final.finish_reason == "stop"
    assert final.usage.input_tokens == 10
    assert final.usage.output_tokens == 5


@pytest.mark.parametrize(
    ("status", "expected_retryable"),
    [(429, True), (500, True), (401, False), (400, False)],
)
async def test_http_errors_become_provider_errors(status: int, expected_retryable: bool) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            status,
            json={"type": "error", "error": {"type": "api_error", "message": "nope"}},
        )

    adapter = make_adapter(handler)
    with pytest.raises(ProviderError) as excinfo:
        await adapter.generate([ChatMessage.user("Hi")])

    assert excinfo.value.provider == "anthropic"
    assert excinfo.value.status_code == status
    assert excinfo.value.retryable is expected_retryable
