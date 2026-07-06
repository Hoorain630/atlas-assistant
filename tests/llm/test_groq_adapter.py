"""GroqAdapter unit tests against mocked responses - no real API calls."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

import httpx
import pytest
from openai import AsyncOpenAI

from assistant.core.config import LLMProviderSettings
from assistant.core.errors import ConfigurationError
from assistant.llm.adapters.groq import GroqAdapter
from assistant.llm.errors import ProviderError
from assistant.llm.types import ChatMessage

MODEL = "llama-3.3-70b-versatile"
GROQ_BASE = "https://api.groq.com/openai/v1"


def make_adapter(handler: Callable[[httpx.Request], httpx.Response]) -> GroqAdapter:
    http_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    client = AsyncOpenAI(
        api_key="test-key", base_url=GROQ_BASE, http_client=http_client, max_retries=0
    )
    return GroqAdapter(name="groq", model=MODEL, client=client)


async def test_from_settings_defaults_to_groq_base_url_and_key_env(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """GROQ_API_KEY is the default key variable; the base_url is preset."""
    monkeypatch.setenv("GROQ_API_KEY", "gsk-test")
    settings = LLMProviderSettings(type="groq", model=MODEL)

    adapter = GroqAdapter.from_settings("groq", settings)
    try:
        assert adapter.name == "groq"
        assert adapter.model == MODEL
        assert str(adapter._client.base_url).rstrip("/") == GROQ_BASE
        assert adapter._client.api_key == "gsk-test"
    finally:
        await adapter.aclose()


async def test_from_settings_requires_the_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    settings = LLMProviderSettings(type="groq", model=MODEL)

    with pytest.raises(ConfigurationError, match="GROQ_API_KEY"):
        GroqAdapter.from_settings("groq", settings)


async def test_generate_normalizes_response_and_request() -> None:
    captured: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["body"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "id": "chatcmpl-groq",
                "object": "chat.completion",
                "created": 1,
                "model": MODEL,
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": "Fast answer"},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {"prompt_tokens": 6, "completion_tokens": 2, "total_tokens": 8},
            },
        )

    adapter = make_adapter(handler)
    result = await adapter.generate(
        [ChatMessage.system("Be brief."), ChatMessage.user("Hi")]
    )

    assert captured["url"] == f"{GROQ_BASE}/chat/completions"
    assert captured["body"]["model"] == MODEL
    assert captured["body"]["messages"][0] == {"role": "system", "content": "Be brief."}
    assert result.message.content == "Fast answer"
    assert result.provider == "groq"
    assert result.finish_reason == "stop"
    assert result.usage.input_tokens == 6
    assert result.usage.output_tokens == 2


@pytest.mark.parametrize(
    ("status", "expected_retryable"),
    [(429, True), (503, True), (401, False)],
)
async def test_http_errors_become_provider_errors(status: int, expected_retryable: bool) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            status, json={"error": {"message": "nope", "type": "api_error"}}
        )

    adapter = make_adapter(handler)
    with pytest.raises(ProviderError) as excinfo:
        await adapter.generate([ChatMessage.user("Hi")])

    assert excinfo.value.provider == "groq"
    assert excinfo.value.status_code == status
    assert excinfo.value.retryable is expected_retryable
