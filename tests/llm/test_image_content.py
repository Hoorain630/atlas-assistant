"""Image content reaches the wire through each adapter (mocked HTTP)."""

from __future__ import annotations

import base64
import json

import httpx
from anthropic import AsyncAnthropic
from google import genai
from google.genai import types as genai_types
from openai import AsyncOpenAI

from assistant.llm.adapters.anthropic import AnthropicAdapter
from assistant.llm.adapters.gemini import GeminiAdapter
from assistant.llm.adapters.openai_compat import OpenAICompatAdapter
from assistant.llm.types import ChatMessage, ImageContent

_PNG = b"\x89PNG\r\n\x1a\nfake-image-bytes"
_B64 = base64.b64encode(_PNG).decode()


def _user_with_image() -> list[ChatMessage]:
    return [ChatMessage.user("What is this?", images=(ImageContent(data=_PNG),))]


async def test_anthropic_sends_base64_image_block() -> None:
    captured: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["body"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "id": "m",
                "type": "message",
                "role": "assistant",
                "model": "claude-opus-4-8",
                "content": [{"type": "text", "text": "a cat"}],
                "stop_reason": "end_turn",
                "stop_sequence": None,
                "usage": {"input_tokens": 5, "output_tokens": 2},
            },
        )

    client = AsyncAnthropic(
        api_key="k",
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
        max_retries=0,
    )
    adapter = AnthropicAdapter(name="anthropic", model="claude-opus-4-8", client=client)
    await adapter.generate(_user_with_image())

    content = captured["body"]["messages"][0]["content"]
    image_block = next(b for b in content if b["type"] == "image")
    assert image_block["source"]["type"] == "base64"
    assert image_block["source"]["media_type"] == "image/png"
    assert image_block["source"]["data"] == _B64


async def test_openai_sends_image_url_data_uri() -> None:
    captured: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["body"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "id": "c",
                "object": "chat.completion",
                "created": 1,
                "model": "gpt-4o",
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": "a cat"},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {"prompt_tokens": 5, "completion_tokens": 2, "total_tokens": 7},
            },
        )

    client = AsyncOpenAI(
        api_key="k",
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
        max_retries=0,
    )
    adapter = OpenAICompatAdapter(name="openai", model="gpt-4o", client=client)
    await adapter.generate(_user_with_image())

    parts = captured["body"]["messages"][0]["content"]
    image_part = next(p for p in parts if p["type"] == "image_url")
    assert image_part["image_url"]["url"] == f"data:image/png;base64,{_B64}"


async def test_gemini_sends_inline_image_bytes() -> None:
    captured: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["body"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "content": {"role": "model", "parts": [{"text": "a cat"}]},
                        "finishReason": "STOP",
                        "index": 0,
                    }
                ],
                "usageMetadata": {
                    "promptTokenCount": 5,
                    "candidatesTokenCount": 2,
                    "totalTokenCount": 7,
                },
            },
        )

    transport = httpx.MockTransport(handler)
    client = genai.Client(
        api_key="k",
        http_options=genai_types.HttpOptions(
            client_args={"transport": transport}, async_client_args={"transport": transport}
        ),
    )
    adapter = GeminiAdapter(name="gemini", model="gemini-3.5-flash", client=client)
    await adapter.generate(_user_with_image())

    # The base64 image data must appear in the inline-data part on the wire.
    body_text = json.dumps(captured["body"])
    assert _B64 in body_text
    assert "image/png" in body_text
