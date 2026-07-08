"""Adapter for the Anthropic Messages API (official ``anthropic`` SDK).

The only module in the codebase allowed to import ``anthropic``.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Sequence
from typing import Any, cast

import anthropic
from anthropic import AsyncAnthropic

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
    "end_turn": "stop",
    "stop_sequence": "stop",
    "tool_use": "tool_calls",
    "max_tokens": "max_tokens",
}

_RETRYABLE_STATUS = frozenset({408, 409, 429})


class AnthropicAdapter:
    """:class:`~assistant.llm.provider.LLMProvider` backed by Anthropic."""

    def __init__(
        self,
        *,
        name: str,
        model: str,
        client: AsyncAnthropic,
        max_tokens: int = 8192,
    ) -> None:
        self.name = name
        self.model = model
        self._client = client
        self._max_tokens = max_tokens

    @classmethod
    def from_settings(cls, name: str, settings: LLMProviderSettings) -> AnthropicAdapter:
        """Build from config, resolving the API key from the environment.

        Raises:
            ConfigurationError: If ``api_key_env`` is absent or the variable unset.
        """
        if not settings.api_key_env:
            raise ConfigurationError(
                f"LLM provider {name!r}: 'api_key_env' is required for type 'anthropic'"
            )
        api_key = resolve_api_key(settings.api_key_env)
        if not api_key:
            raise ConfigurationError(
                f"LLM provider {name!r}: '{settings.api_key_env}' not found - store it "
                f"with 'assistant secrets set {settings.api_key_env}' (or set it in .env)"
            )
        client = AsyncAnthropic(api_key=api_key, base_url=settings.base_url)
        return cls(name=name, model=settings.model, client=client, max_tokens=settings.max_tokens)

    async def generate(
        self,
        messages: Sequence[ChatMessage],
        *,
        tools: Sequence[ToolSpec] = (),
        max_tokens: int | None = None,
    ) -> ChatResult:
        request = self._build_request(messages, tools, max_tokens)
        try:
            response = await self._client.messages.create(**request)
        except anthropic.APIError as exc:
            raise self._translate(exc) from exc
        return self._to_result(response)

    async def stream(
        self,
        messages: Sequence[ChatMessage],
        *,
        tools: Sequence[ToolSpec] = (),
        max_tokens: int | None = None,
    ) -> AsyncIterator[ChatChunk]:
        request = self._build_request(messages, tools, max_tokens)
        try:
            async with self._client.messages.stream(**request) as stream:
                async for text in stream.text_stream:
                    yield ChatChunk(text=text)
                final = await stream.get_final_message()
        except anthropic.APIError as exc:
            raise self._translate(exc) from exc
        yield ChatChunk(result=self._to_result(final))

    async def aclose(self) -> None:
        await self._client.close()

    # -- translation -------------------------------------------------------

    def _build_request(
        self,
        messages: Sequence[ChatMessage],
        tools: Sequence[ToolSpec],
        max_tokens: int | None,
    ) -> dict[str, Any]:
        system_parts: list[str] = []
        payload: list[dict[str, Any]] = []
        for message in messages:
            if message.role == "system":
                system_parts.append(message.content)
            else:
                payload.append(self._convert_message(message))

        request: dict[str, Any] = {
            "model": self.model,
            "max_tokens": max_tokens or self._max_tokens,
            "messages": payload,
        }
        if system_parts:
            request["system"] = "\n\n".join(system_parts)
        if tools:
            request["tools"] = [
                {
                    "name": tool.name,
                    "description": tool.description,
                    "input_schema": dict(tool.parameters),
                }
                for tool in tools
            ]
        return request

    def _convert_message(self, message: ChatMessage) -> dict[str, Any]:
        if message.role == "user":
            if not message.images:
                return {"role": "user", "content": message.content}
            user_blocks: list[dict[str, Any]] = []
            if message.content:
                user_blocks.append({"type": "text", "text": message.content})
            for image in message.images:
                user_blocks.append(
                    {
                        "type": "image",
                        "source": {
                            "type": "base64",
                            "media_type": image.media_type,
                            "data": image.as_base64(),
                        },
                    }
                )
            return {"role": "user", "content": user_blocks}
        if message.role == "assistant":
            blocks: list[dict[str, Any]] = []
            if message.content:
                blocks.append({"type": "text", "text": message.content})
            for call in message.tool_calls:
                blocks.append(
                    {
                        "type": "tool_use",
                        "id": call.id,
                        "name": call.name,
                        "input": dict(call.arguments),
                    }
                )
            return {"role": "assistant", "content": blocks}
        if message.role == "tool":
            if not message.tool_call_id:
                raise ValueError("a 'tool' message requires tool_call_id")
            # Anthropic represents tool results as user-turn content blocks.
            return {
                "role": "user",
                "content": [
                    {
                        "type": "tool_result",
                        "tool_use_id": message.tool_call_id,
                        "content": message.content,
                    }
                ],
            }
        raise ValueError(f"unsupported message role {message.role!r}")

    def _to_result(self, response: anthropic.types.Message) -> ChatResult:
        text_parts: list[str] = []
        tool_calls: list[ToolCall] = []
        for block in response.content:
            if block.type == "text":
                text_parts.append(block.text)
            elif block.type == "tool_use":
                tool_calls.append(
                    ToolCall(
                        id=block.id,
                        name=block.name,
                        arguments=cast("dict[str, Any]", block.input),
                    )
                )
        finish = _FINISH_REASONS.get(response.stop_reason or "", "other")
        usage = Usage(
            input_tokens=response.usage.input_tokens,
            output_tokens=response.usage.output_tokens,
        )
        return ChatResult(
            message=ChatMessage(
                role="assistant",
                content="".join(text_parts),
                tool_calls=tuple(tool_calls),
            ),
            model=response.model,
            provider=self.name,
            finish_reason=finish,
            usage=usage,
        )

    def _translate(self, exc: anthropic.APIError) -> ProviderError:
        if isinstance(exc, anthropic.APIStatusError):
            retryable = exc.status_code in _RETRYABLE_STATUS or exc.status_code >= 500
            return ProviderError(
                f"anthropic request failed (HTTP {exc.status_code}): {exc.message}",
                provider=self.name,
                retryable=retryable,
                status_code=exc.status_code,
            )
        # Connection errors and timeouts: no response ever arrived.
        return ProviderError(
            f"anthropic request failed: {exc}", provider=self.name, retryable=True
        )
