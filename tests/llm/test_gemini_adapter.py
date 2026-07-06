"""GeminiAdapter unit tests against mocked HTTP - no real API calls."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

import httpx
import pytest
from google import genai
from google.genai import types as genai_types

from assistant.llm.adapters.gemini import GeminiAdapter
from assistant.llm.errors import ProviderError
from assistant.llm.types import ChatMessage, ToolCall, ToolSpec

MODEL = "gemini-3.5-flash"


def make_adapter(handler: Callable[[httpx.Request], httpx.Response]) -> GeminiAdapter:
    transport = httpx.MockTransport(handler)
    client = genai.Client(
        api_key="test-key",
        http_options=genai_types.HttpOptions(
            client_args={"transport": transport},
            async_client_args={"transport": transport},
        ),
    )
    return GeminiAdapter(name="gemini", model=MODEL, client=client)


def generate_response(
    *,
    parts: list[dict[str, Any]],
    finish_reason: str = "STOP",
    prompt_tokens: int = 10,
    output_tokens: int = 5,
) -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "candidates": [
                {
                    "content": {"role": "model", "parts": parts},
                    "finishReason": finish_reason,
                    "index": 0,
                }
            ],
            "usageMetadata": {
                "promptTokenCount": prompt_tokens,
                "candidatesTokenCount": output_tokens,
                "totalTokenCount": prompt_tokens + output_tokens,
            },
        },
    )


async def test_generate_normalizes_response_and_request() -> None:
    captured: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["path"] = request.url.path
        captured["body"] = json.loads(request.content)
        return generate_response(parts=[{"text": "Hello!"}])

    adapter = make_adapter(handler)
    result = await adapter.generate(
        [ChatMessage.system("Be brief."), ChatMessage.user("Hi")]
    )

    assert result.message.role == "assistant"
    assert result.message.content == "Hello!"
    assert result.finish_reason == "stop"
    assert result.provider == "gemini"
    assert result.usage.input_tokens == 10
    assert result.usage.output_tokens == 5

    assert f"models/{MODEL}:generateContent" in captured["path"]
    body = captured["body"]
    # System role is lifted out of contents into systemInstruction.
    assert "Be brief." in json.dumps(body["systemInstruction"])
    assert body["contents"] == [{"role": "user", "parts": [{"text": "Hi"}]}]


async def test_generate_translates_function_calls() -> None:
    captured: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["body"] = json.loads(request.content)
        return generate_response(
            parts=[
                {"text": "Checking."},
                {"functionCall": {"name": "get_time", "args": {"timezone": "UTC"}}},
            ],
            finish_reason="STOP",  # Gemini reports STOP even for tool requests
        )

    tool = ToolSpec(
        name="get_time",
        description="Get the current time.",
        parameters={"type": "object", "properties": {"timezone": {"type": "string"}}},
    )
    adapter = make_adapter(handler)
    result = await adapter.generate([ChatMessage.user("What time is it?")], tools=[tool])

    assert result.finish_reason == "tool_calls"
    # No id on the wire -> a stable synthesized id.
    assert result.message.tool_calls == (
        ToolCall(id="get_time-0", name="get_time", arguments={"timezone": "UTC"}),
    )
    declaration = captured["body"]["tools"][0]["functionDeclarations"][0]
    assert declaration["name"] == "get_time"
    # The SDK sends this particular field in snake_case on the wire.
    assert declaration["parameters_json_schema"]["type"] == "object"


async def test_tool_result_message_becomes_function_response() -> None:
    captured: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["body"] = json.loads(request.content)
        return generate_response(parts=[{"text": "It is noon."}])

    adapter = make_adapter(handler)
    history = [
        ChatMessage.user("What time is it?"),
        ChatMessage.assistant(
            "", tool_calls=(ToolCall(id="get_time-0", name="get_time", arguments={}),)
        ),
        ChatMessage.tool_result("get_time-0", "12:00"),
    ]
    await adapter.generate(history)

    contents = captured["body"]["contents"]
    assert contents[1]["role"] == "model"
    assert contents[1]["parts"][0]["functionCall"]["name"] == "get_time"
    # The function response is matched by *name*, recovered from the call id.
    assert contents[2]["role"] == "tool"
    assert contents[2]["parts"][0]["functionResponse"] == {
        "name": "get_time",
        "response": {"result": "12:00"},
    }


async def test_tool_result_with_unknown_call_id_is_an_error() -> None:
    adapter = make_adapter(lambda request: generate_response(parts=[{"text": "x"}]))
    with pytest.raises(ValueError, match="unknown call id"):
        await adapter.generate([ChatMessage.tool_result("missing-id", "12:00")])


async def test_stream_yields_deltas_then_final_result() -> None:
    captured: dict[str, Any] = {}
    chunks = [
        {"candidates": [{"content": {"role": "model", "parts": [{"text": "Hel"}]}, "index": 0}]},
        {
            "candidates": [
                {
                    "content": {"role": "model", "parts": [{"text": "lo"}]},
                    "finishReason": "STOP",
                    "index": 0,
                }
            ],
            "usageMetadata": {
                "promptTokenCount": 10,
                "candidatesTokenCount": 5,
                "totalTokenCount": 15,
            },
        },
    ]
    sse = "".join(f"data: {json.dumps(chunk)}\r\n\r\n" for chunk in chunks)

    def handler(request: httpx.Request) -> httpx.Response:
        captured["path"] = request.url.path
        return httpx.Response(
            200, headers={"content-type": "text/event-stream"}, content=sse.encode()
        )

    adapter = make_adapter(handler)
    texts: list[str] = []
    final = None
    async for piece in adapter.stream([ChatMessage.user("Hi")]):
        if piece.text:
            texts.append(piece.text)
        if piece.result is not None:
            final = piece.result

    assert f"models/{MODEL}:streamGenerateContent" in captured["path"]
    assert "".join(texts) == "Hello"
    assert final is not None
    assert final.message.content == "Hello"
    assert final.finish_reason == "stop"
    assert final.usage.input_tokens == 10
    assert final.usage.output_tokens == 5


async def test_stream_assembles_function_calls() -> None:
    chunks = [
        {
            "candidates": [
                {
                    "content": {
                        "role": "model",
                        "parts": [
                            {"functionCall": {"name": "get_time", "args": {"timezone": "UTC"}}}
                        ],
                    },
                    "finishReason": "STOP",
                    "index": 0,
                }
            ],
            "usageMetadata": {
                "promptTokenCount": 8,
                "candidatesTokenCount": 2,
                "totalTokenCount": 10,
            },
        },
    ]
    sse = "".join(f"data: {json.dumps(chunk)}\r\n\r\n" for chunk in chunks)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, headers={"content-type": "text/event-stream"}, content=sse.encode()
        )

    adapter = make_adapter(handler)
    final = None
    async for piece in adapter.stream([ChatMessage.user("What time is it?")]):
        if piece.result is not None:
            final = piece.result

    assert final is not None
    assert final.finish_reason == "tool_calls"
    assert final.message.tool_calls == (
        ToolCall(id="get_time-0", name="get_time", arguments={"timezone": "UTC"}),
    )


@pytest.mark.parametrize(
    ("status", "expected_retryable"),
    [(429, True), (500, True), (403, False), (400, False)],
)
async def test_http_errors_become_provider_errors(status: int, expected_retryable: bool) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            status,
            json={"error": {"code": status, "message": "nope", "status": "ERROR"}},
        )

    adapter = make_adapter(handler)
    with pytest.raises(ProviderError) as excinfo:
        await adapter.generate([ChatMessage.user("Hi")])

    assert excinfo.value.provider == "gemini"
    assert excinfo.value.status_code == status
    assert excinfo.value.retryable is expected_retryable
