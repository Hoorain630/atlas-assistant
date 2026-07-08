"""Adapter for OpenAI-compatible chat-completions endpoints.

One adapter covers OpenAI itself plus every service speaking the same wire
format - Groq, OpenRouter, Ollama, and LM Studio are config entries with a
``base_url``, not new code. The only module allowed to import ``openai``.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator, Sequence
from typing import Any, ClassVar, Self

import openai
from openai import AsyncOpenAI

from assistant.core.config import LLMProviderSettings
from assistant.core.errors import ConfigurationError
from assistant.llm.errors import ProviderError
from assistant.llm.types import (
    ChatChunk,
    ChatMessage,
    ChatResult,
    FinishReason,
    ToolCall,
    ToolSpec,
    Usage,
)
from assistant.security.secrets import resolve_api_key

_FINISH_REASONS: dict[str, FinishReason] = {
    "stop": "stop",
    "tool_calls": "tool_calls",
    "function_call": "tool_calls",
    "length": "max_tokens",
}

_RETRYABLE_STATUS = frozenset({408, 409, 429})


class _PartialToolCall:
    """Accumulates one tool call from streamed fragments."""

    __slots__ = ("arguments", "id", "name")

    def __init__(self) -> None:
        self.id = ""
        self.name = ""
        self.arguments = ""


class OpenAICompatAdapter:
    """:class:`~assistant.llm.provider.LLMProvider` for OpenAI-compatible APIs.

    Subclasses preset :data:`_DEFAULT_BASE_URL` / :data:`_DEFAULT_API_KEY_ENV`
    to turn a hosted service into a named provider type (see ``groq.py`` and
    ``ollama.py``) without duplicating any wire logic.
    """

    _DEFAULT_BASE_URL: ClassVar[str | None] = None  # None -> the SDK's default (OpenAI)
    _DEFAULT_API_KEY_ENV: ClassVar[str | None] = None  # None -> no key required

    def __init__(
        self,
        *,
        name: str,
        model: str,
        client: AsyncOpenAI,
        max_tokens: int = 8192,
        stream_usage: bool = True,
    ) -> None:
        self.name = name
        self.model = model
        self._client = client
        self._max_tokens = max_tokens
        self._stream_usage = stream_usage

    @classmethod
    def from_settings(cls, name: str, settings: LLMProviderSettings) -> Self:
        """Build from config, applying the class's base-URL / key-env presets.

        The key variable is ``settings.api_key_env`` if set, else the class
        default. When neither applies (local endpoints such as Ollama or
        LM Studio), a placeholder key is sent - those servers ignore it.

        Raises:
            ConfigurationError: If the applicable key variable is unset.
        """
        api_key: str | None = None
        key_env = settings.api_key_env or cls._DEFAULT_API_KEY_ENV
        if key_env:
            api_key = resolve_api_key(key_env)
            if not api_key:
                raise ConfigurationError(
                    f"LLM provider {name!r}: '{key_env}' not found - store it with "
                    f"'assistant secrets set {key_env}' (or set it in .env)"
                )
        client = AsyncOpenAI(
            api_key=api_key or "not-needed",
            base_url=settings.base_url or cls._DEFAULT_BASE_URL,
        )
        return cls(
            name=name,
            model=settings.model,
            client=client,
            max_tokens=settings.max_tokens,
            stream_usage=settings.stream_usage,
        )

    async def generate(
        self,
        messages: Sequence[ChatMessage],
        *,
        tools: Sequence[ToolSpec] = (),
        max_tokens: int | None = None,
    ) -> ChatResult:
        request = self._build_request(messages, tools, max_tokens)
        try:
            response = await self._client.chat.completions.create(**request)
        except openai.OpenAIError as exc:
            raise self._translate(exc) from exc

        if not response.choices:
            raise ProviderError(
                "provider returned no choices", provider=self.name, retryable=True
            )
        choice = response.choices[0]
        tool_calls = tuple(
            ToolCall(
                id=call.id,
                name=call.function.name,
                arguments=self._parse_arguments(call.function.arguments),
            )
            for call in choice.message.tool_calls or []
            if call.type == "function"
        )
        usage = Usage()
        if response.usage is not None:
            usage = Usage(
                input_tokens=response.usage.prompt_tokens,
                output_tokens=response.usage.completion_tokens,
            )
        return ChatResult(
            message=ChatMessage(
                role="assistant",
                content=choice.message.content or "",
                tool_calls=tool_calls,
            ),
            model=response.model,
            provider=self.name,
            finish_reason=_FINISH_REASONS.get(choice.finish_reason or "", "other"),
            usage=usage,
        )

    async def stream(
        self,
        messages: Sequence[ChatMessage],
        *,
        tools: Sequence[ToolSpec] = (),
        max_tokens: int | None = None,
    ) -> AsyncIterator[ChatChunk]:
        request = self._build_request(messages, tools, max_tokens)
        request["stream"] = True
        if self._stream_usage:
            # Asks for a final usage chunk. Supported by OpenAI/Groq/OpenRouter;
            # disable via `stream_usage: false` for servers that reject it.
            request["stream_options"] = {"include_usage": True}

        text_parts: list[str] = []
        partials: dict[int, _PartialToolCall] = {}
        finish_raw = ""
        usage = Usage()
        try:
            response = await self._client.chat.completions.create(**request)
            async for chunk in response:
                if chunk.usage is not None:
                    usage = Usage(
                        input_tokens=chunk.usage.prompt_tokens,
                        output_tokens=chunk.usage.completion_tokens,
                    )
                if not chunk.choices:
                    continue
                choice = chunk.choices[0]
                if choice.finish_reason:
                    finish_raw = choice.finish_reason
                delta = choice.delta
                if delta is None:
                    continue
                if delta.content:
                    text_parts.append(delta.content)
                    yield ChatChunk(text=delta.content)
                for fragment in delta.tool_calls or []:
                    partial = partials.setdefault(fragment.index, _PartialToolCall())
                    if fragment.id:
                        partial.id = fragment.id
                    if fragment.function is not None:
                        if fragment.function.name:
                            partial.name = fragment.function.name
                        if fragment.function.arguments:
                            partial.arguments += fragment.function.arguments
        except openai.OpenAIError as exc:
            raise self._translate(exc) from exc

        tool_calls = tuple(
            ToolCall(
                id=partial.id,
                name=partial.name,
                arguments=self._parse_arguments(partial.arguments),
            )
            for _, partial in sorted(partials.items())
        )
        result = ChatResult(
            message=ChatMessage(
                role="assistant", content="".join(text_parts), tool_calls=tool_calls
            ),
            model=self.model,
            provider=self.name,
            finish_reason=_FINISH_REASONS.get(finish_raw, "other"),
            usage=usage,
        )
        yield ChatChunk(result=result)

    async def aclose(self) -> None:
        await self._client.close()

    # -- translation -------------------------------------------------------

    def _build_request(
        self,
        messages: Sequence[ChatMessage],
        tools: Sequence[ToolSpec],
        max_tokens: int | None,
    ) -> dict[str, Any]:
        request: dict[str, Any] = {
            "model": self.model,
            "messages": [self._convert_message(m) for m in messages],
            "max_tokens": max_tokens or self._max_tokens,
        }
        if tools:
            request["tools"] = [
                {
                    "type": "function",
                    "function": {
                        "name": tool.name,
                        "description": tool.description,
                        "parameters": dict(tool.parameters),
                    },
                }
                for tool in tools
            ]
        return request

    def _convert_message(self, message: ChatMessage) -> dict[str, Any]:
        if message.role == "user" and message.images:
            parts: list[dict[str, Any]] = []
            if message.content:
                parts.append({"type": "text", "text": message.content})
            for image in message.images:
                parts.append(
                    {"type": "image_url", "image_url": {"url": image.as_data_url()}}
                )
            return {"role": "user", "content": parts}
        if message.role in ("system", "user"):
            return {"role": message.role, "content": message.content}
        if message.role == "assistant":
            converted: dict[str, Any] = {
                "role": "assistant",
                "content": message.content or None,
            }
            if message.tool_calls:
                converted["tool_calls"] = [
                    {
                        "id": call.id,
                        "type": "function",
                        "function": {
                            "name": call.name,
                            "arguments": json.dumps(dict(call.arguments)),
                        },
                    }
                    for call in message.tool_calls
                ]
            return converted
        if message.role == "tool":
            if not message.tool_call_id:
                raise ValueError("a 'tool' message requires tool_call_id")
            return {
                "role": "tool",
                "tool_call_id": message.tool_call_id,
                "content": message.content,
            }
        raise ValueError(f"unsupported message role {message.role!r}")

    def _parse_arguments(self, raw: str | None) -> dict[str, Any]:
        if not raw:
            return {}
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ProviderError(
                f"model produced malformed tool-call arguments: {raw[:200]!r}",
                provider=self.name,
            ) from exc
        if not isinstance(parsed, dict):
            raise ProviderError(
                f"tool-call arguments must be a JSON object, got: {raw[:200]!r}",
                provider=self.name,
            )
        return parsed

    def _translate(self, exc: openai.OpenAIError) -> ProviderError:
        if isinstance(exc, openai.APIStatusError):
            retryable = exc.status_code in _RETRYABLE_STATUS or exc.status_code >= 500
            return ProviderError(
                f"{self.name} request failed (HTTP {exc.status_code}): {exc.message}",
                provider=self.name,
                retryable=retryable,
                status_code=exc.status_code,
            )
        return ProviderError(
            f"{self.name} request failed: {exc}", provider=self.name, retryable=True
        )
