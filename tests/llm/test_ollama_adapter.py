"""OllamaAdapter unit tests against a mocked local endpoint - no real server."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

import httpx
import pytest
from openai import AsyncOpenAI

from assistant.core.config import LLMProviderSettings
from assistant.core.errors import ConfigurationError
from assistant.llm.adapters.ollama import OllamaAdapter
from assistant.llm.types import ChatMessage

MODEL = "llama3.2"
LOCAL_BASE = "http://localhost:11434/v1"


def make_adapter(handler: Callable[[httpx.Request], httpx.Response]) -> OllamaAdapter:
    http_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    client = AsyncOpenAI(
        api_key="not-needed", base_url=LOCAL_BASE, http_client=http_client, max_retries=0
    )
    return OllamaAdapter(name="ollama", model=MODEL, client=client)


async def test_from_settings_needs_no_api_key_and_defaults_to_localhost(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """No api_key_env configured -> no env var demanded, placeholder key sent."""
    monkeypatch.delenv("OLLAMA_API_KEY", raising=False)
    settings = LLMProviderSettings(type="ollama", model=MODEL)

    adapter = OllamaAdapter.from_settings("ollama", settings)
    try:
        assert adapter.name == "ollama"
        assert adapter.model == MODEL
        assert str(adapter._client.base_url).rstrip("/") == LOCAL_BASE
        assert adapter._client.api_key == "not-needed"
    finally:
        await adapter.aclose()


async def test_from_settings_honors_custom_base_url_and_optional_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A remote Ollama behind a proxy can still demand a token via api_key_env."""
    monkeypatch.setenv("OLLAMA_PROXY_TOKEN", "secret")
    settings = LLMProviderSettings(
        type="ollama",
        model=MODEL,
        base_url="http://192.168.1.10:11434/v1",
        api_key_env="OLLAMA_PROXY_TOKEN",
    )

    adapter = OllamaAdapter.from_settings("ollama", settings)
    try:
        assert str(adapter._client.base_url).rstrip("/") == "http://192.168.1.10:11434/v1"
        assert adapter._client.api_key == "secret"
    finally:
        await adapter.aclose()

    monkeypatch.delenv("OLLAMA_PROXY_TOKEN")
    with pytest.raises(ConfigurationError, match="OLLAMA_PROXY_TOKEN"):
        OllamaAdapter.from_settings("ollama", settings)


async def test_generate_hits_local_endpoint_and_normalizes() -> None:
    captured: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["body"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "id": "chatcmpl-ollama",
                "object": "chat.completion",
                "created": 1,
                "model": MODEL,
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": "Hello from local"},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {"prompt_tokens": 4, "completion_tokens": 3, "total_tokens": 7},
            },
        )

    adapter = make_adapter(handler)
    result = await adapter.generate([ChatMessage.user("Hi")])

    assert captured["url"] == f"{LOCAL_BASE}/chat/completions"
    assert captured["body"]["model"] == MODEL
    assert result.message.content == "Hello from local"
    assert result.provider == "ollama"
    assert result.finish_reason == "stop"
    assert result.usage.total_tokens == 7


async def test_stream_yields_deltas_from_local_endpoint() -> None:
    base = {"id": "c1", "object": "chat.completion.chunk", "created": 1, "model": MODEL}
    deltas = [
        {"choices": [{"index": 0, "delta": {"content": "Hel"}, "finish_reason": None}]},
        {"choices": [{"index": 0, "delta": {"content": "lo"}, "finish_reason": "stop"}]},
    ]
    body = "".join(f"data: {json.dumps(base | d)}\n\n" for d in deltas) + "data: [DONE]\n\n"

    def handler(request: httpx.Request) -> httpx.Response:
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

    assert "".join(texts) == "Hello"
    assert final is not None
    assert final.message.content == "Hello"
    assert final.finish_reason == "stop"
    # This local mock sent no usage chunk - the adapter must not invent one.
    assert final.usage.total_tokens == 0
