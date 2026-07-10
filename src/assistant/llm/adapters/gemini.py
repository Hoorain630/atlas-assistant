"""Adapter for the Gemini API (official ``google-genai`` SDK).

The only module in the codebase allowed to import ``google.genai``.
Uses the unified Gen AI SDK - not the deprecated ``google-generativeai``.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Sequence
from typing import Any, cast

import httpx
from google import genai
from google.genai import errors as genai_errors
from google.genai import types as genai_types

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
    "STOP": "stop",
    "MAX_TOKENS": "max_tokens",
}

_RETRYABLE_STATUS = frozenset({408, 409, 429})


class GeminiAdapter:
    """:class:`~assistant.llm.provider.LLMProvider` backed by the Gemini API."""

    def __init__(
        self,
        *,
        name: str,
        model: str,
        client: genai.Client,
        max_tokens: int = 8192,
    ) -> None:
        self.name = name
        self.model = model
        self._client = client
        self._max_tokens = max_tokens

    @classmethod
    def from_settings(cls, name: str, settings: LLMProviderSettings) -> GeminiAdapter:
        """Build from config, resolving the API key from the environment.

        Raises:
            ConfigurationError: If ``api_key_env`` is absent or the variable unset.
        """
        if not settings.api_key_env:
            raise ConfigurationError(
                f"LLM provider {name!r}: 'api_key_env' is required for type 'gemini'"
            )
        api_key = resolve_api_key(settings.api_key_env)
        if not api_key:
            raise ConfigurationError(
                f"LLM provider {name!r}: '{settings.api_key_env}' not found - store it "
                f"with 'assistant secrets set {settings.api_key_env}' (or set it in .env)"
            )
        http_options: genai_types.HttpOptions | None = None
        if settings.base_url:
            http_options = genai_types.HttpOptions(base_url=settings.base_url)
        client = genai.Client(api_key=api_key, http_options=http_options)
        return cls(name=name, model=settings.model, client=client, max_tokens=settings.max_tokens)

    async def generate(
        self,
        messages: Sequence[ChatMessage],
        *,
        tools: Sequence[ToolSpec] = (),
        max_tokens: int | None = None,
    ) -> ChatResult:
        contents, config = self._build_request(messages, tools, max_tokens)
        try:
            response = await self._client.aio.models.generate_content(
                model=self.model,
                # cast: the SDK's contents union shifts with optional deps
                # (PIL widens it), so list[Content] doesn't check identically
                # in every environment.
                contents=cast(Any, contents),
                config=config,
            )
        except (genai_errors.APIError, httpx.HTTPError) as exc:
            raise self._translate(exc) from exc
        return self._to_result(response)

    async def stream(
        self,
        messages: Sequence[ChatMessage],
        *,
        tools: Sequence[ToolSpec] = (),
        max_tokens: int | None = None,
    ) -> AsyncIterator[ChatChunk]:
        contents, config = self._build_request(messages, tools, max_tokens)
        text_parts: list[str] = []
        tool_calls: list[ToolCall] = []
        finish_raw = ""
        usage = Usage()
        try:
            stream = await self._client.aio.models.generate_content_stream(
                model=self.model,
                contents=cast(Any, contents),  # see generate() - env-dependent union
                config=config,
            )
            async for chunk in stream:
                if chunk.usage_metadata is not None:
                    usage = self._to_usage(chunk.usage_metadata)
                candidate = chunk.candidates[0] if chunk.candidates else None
                if candidate is None:
                    continue
                if candidate.finish_reason is not None:
                    finish_raw = candidate.finish_reason.name
                parts = candidate.content.parts if candidate.content else None
                for part in parts or []:
                    if part.text:
                        text_parts.append(part.text)
                        yield ChatChunk(text=part.text)
                    if part.function_call is not None:
                        tool_calls.append(
                            self._to_tool_call(part.function_call, index=len(tool_calls))
                        )
        except (genai_errors.APIError, httpx.HTTPError) as exc:
            raise self._translate(exc) from exc

        result = ChatResult(
            message=ChatMessage(
                role="assistant",
                content="".join(text_parts),
                tool_calls=tuple(tool_calls),
            ),
            model=self.model,
            provider=self.name,
            finish_reason=self._normalize_finish(finish_raw, bool(tool_calls)),
            usage=usage,
        )
        yield ChatChunk(result=result)

    async def aclose(self) -> None:
        # The SDK exposes no public async close; the underlying httpx client
        # is released with the process. Kept for protocol symmetry.
        return

    # -- translation -------------------------------------------------------

    def _build_request(
        self,
        messages: Sequence[ChatMessage],
        tools: Sequence[ToolSpec],
        max_tokens: int | None,
    ) -> tuple[list[genai_types.Content], genai_types.GenerateContentConfig]:
        system_parts: list[str] = []
        contents: list[genai_types.Content] = []
        # Gemini matches function responses by *name*, but our tool messages
        # carry only the call id - recover names from prior assistant turns.
        call_names: dict[str, str] = {}

        for message in messages:
            if message.role == "system":
                system_parts.append(message.content)
                continue
            for call in message.tool_calls:
                call_names[call.id] = call.name
            contents.append(self._convert_message(message, call_names))

        config = genai_types.GenerateContentConfig(
            max_output_tokens=max_tokens or self._max_tokens,
            system_instruction="\n\n".join(system_parts) or None,
            tools=[
                genai_types.Tool(
                    function_declarations=[
                        genai_types.FunctionDeclaration(
                            name=tool.name,
                            description=tool.description,
                            parameters_json_schema=dict(tool.parameters),
                        )
                        for tool in tools
                    ]
                )
            ]
            if tools
            else None,
        )
        return contents, config

    def _convert_message(
        self, message: ChatMessage, call_names: dict[str, str]
    ) -> genai_types.Content:
        if message.role == "user":
            user_parts: list[genai_types.Part] = []
            if message.content or not message.images:
                user_parts.append(genai_types.Part(text=message.content))
            for image in message.images:
                user_parts.append(
                    genai_types.Part.from_bytes(data=image.data, mime_type=image.media_type)
                )
            return genai_types.Content(role="user", parts=user_parts)
        if message.role == "assistant":
            parts: list[genai_types.Part] = []
            if message.content:
                parts.append(genai_types.Part(text=message.content))
            for call in message.tool_calls:
                parts.append(
                    genai_types.Part(
                        function_call=genai_types.FunctionCall(
                            name=call.name, args=dict(call.arguments)
                        )
                    )
                )
            return genai_types.Content(role="model", parts=parts)
        if message.role == "tool":
            if not message.tool_call_id:
                raise ValueError("a 'tool' message requires tool_call_id")
            name = call_names.get(message.tool_call_id)
            if name is None:
                raise ValueError(
                    f"tool result references unknown call id {message.tool_call_id!r}; "
                    "the assistant message with the matching tool_calls must precede it"
                )
            return genai_types.Content(
                role="tool",
                parts=[
                    genai_types.Part.from_function_response(
                        name=name, response={"result": message.content}
                    )
                ],
            )
        raise ValueError(f"unsupported message role {message.role!r}")

    def _to_result(self, response: genai_types.GenerateContentResponse) -> ChatResult:
        if not response.candidates:
            raise ProviderError(
                "gemini returned no candidates", provider=self.name, retryable=True
            )
        candidate = response.candidates[0]
        text_parts: list[str] = []
        tool_calls: list[ToolCall] = []
        parts = candidate.content.parts if candidate.content else None
        for part in parts or []:
            if part.text:
                text_parts.append(part.text)
            if part.function_call is not None:
                tool_calls.append(
                    self._to_tool_call(part.function_call, index=len(tool_calls))
                )

        finish_raw = candidate.finish_reason.name if candidate.finish_reason else ""
        usage = Usage()
        if response.usage_metadata is not None:
            usage = self._to_usage(response.usage_metadata)
        return ChatResult(
            message=ChatMessage(
                role="assistant",
                content="".join(text_parts),
                tool_calls=tuple(tool_calls),
            ),
            model=self.model,
            provider=self.name,
            finish_reason=self._normalize_finish(finish_raw, bool(tool_calls)),
            usage=usage,
        )

    def _to_tool_call(self, function_call: genai_types.FunctionCall, *, index: int) -> ToolCall:
        name = function_call.name or ""
        # Gemini function calls may omit ids (matching is by name); synthesize
        # a stable one so the rest of the app can correlate results.
        call_id = function_call.id or f"{name}-{index}"
        arguments: dict[str, Any] = dict(function_call.args or {})
        return ToolCall(id=call_id, name=name, arguments=arguments)

    @staticmethod
    def _to_usage(metadata: genai_types.GenerateContentResponseUsageMetadata) -> Usage:
        return Usage(
            input_tokens=metadata.prompt_token_count or 0,
            output_tokens=metadata.candidates_token_count or 0,
        )

    @staticmethod
    def _normalize_finish(finish_raw: str, has_tool_calls: bool) -> FinishReason:
        # Gemini reports STOP even when it is asking for tools to run.
        if has_tool_calls:
            return "tool_calls"
        return _FINISH_REASONS.get(finish_raw, "other")

    def _translate(self, exc: Exception) -> ProviderError:
        if isinstance(exc, genai_errors.APIError):
            status = exc.code
            retryable = status in _RETRYABLE_STATUS or (status is not None and status >= 500)
            return ProviderError(
                f"gemini request failed (HTTP {status}): {exc.message}",
                provider=self.name,
                retryable=retryable,
                status_code=status,
            )
        # httpx transport errors: no response ever arrived.
        return ProviderError(
            f"gemini request failed: {exc}", provider=self.name, retryable=True
        )
