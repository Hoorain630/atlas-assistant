"""XAIAdapter (Grok) unit tests against mocked responses - no real API calls."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

import httpx
import pytest
from openai import AsyncOpenAI

from assistant.core.config import LLMProviderSettings
from assistant.core.errors import ConfigurationError
from assistant.llm.adapters.xai import XAIAdapter
from assistant.llm.types import ChatMessage

MODEL = "grok-4.3"
XAI_BASE = "https://api.x.ai/v1"


def make_adapter(handler: Callable[[httpx.Request], httpx.Response]) -> XAIAdapter:
    http_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    client = AsyncOpenAI(
        api_key="test-key", base_url=XAI_BASE, http_client=http_client, max_retries=0
    )
    return XAIAdapter(name="grok", model=MODEL, client=client)


async def test_from_settings_defaults_to_xai_base_url_and_key_env(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """XAI_API_KEY is the default key variable; the base_url is preset."""
    monkeypatch.setenv("XAI_API_KEY", "xai-test")
    settings = LLMProviderSettings(type="xai", model=MODEL)

    adapter = XAIAdapter.from_settings("grok", settings)
    try:
        assert adapter.name == "grok"
        assert adapter.model == MODEL
        assert str(adapter._client.base_url).rstrip("/") == XAI_BASE
        assert adapter._client.api_key == "xai-test"
    finally:
        await adapter.aclose()


async def test_from_settings_requires_the_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("XAI_API_KEY", raising=False)
    settings = LLMProviderSettings(type="xai", model=MODEL)

    with pytest.raises(ConfigurationError, match="XAI_API_KEY"):
        XAIAdapter.from_settings("grok", settings)


async def test_generate_normalizes_response_and_request() -> None:
    captured: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["body"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "id": "chatcmpl-grok",
                "object": "chat.completion",
                "created": 1,
                "model": MODEL,
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": "Greetings from Grok"},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {"prompt_tokens": 5, "completion_tokens": 3, "total_tokens": 8},
            },
        )

    adapter = make_adapter(handler)
    result = await adapter.generate([ChatMessage.user("Hi")])

    assert captured["url"] == f"{XAI_BASE}/chat/completions"
    assert captured["body"]["model"] == MODEL
    assert result.message.content == "Greetings from Grok"
    assert result.provider == "grok"
    assert result.finish_reason == "stop"
    assert result.usage.total_tokens == 8
