"""The provider abstraction every adapter implements."""

from __future__ import annotations

from collections.abc import AsyncIterator, Sequence
from typing import Protocol, runtime_checkable

from assistant.llm.types import ChatChunk, ChatMessage, ChatResult, ToolSpec


@runtime_checkable
class LLMProvider(Protocol):
    """A chat-completion backend in provider-neutral terms.

    Implementations must translate vendor errors into
    :class:`assistant.llm.errors.ProviderError` and never leak SDK types.
    """

    name: str
    """Configured provider name (the key under ``llm.providers`` in config)."""

    model: str
    """Model identifier requests are sent to."""

    async def generate(
        self,
        messages: Sequence[ChatMessage],
        *,
        tools: Sequence[ToolSpec] = (),
        max_tokens: int | None = None,
    ) -> ChatResult:
        """Run one non-streaming completion."""
        ...

    def stream(
        self,
        messages: Sequence[ChatMessage],
        *,
        tools: Sequence[ToolSpec] = (),
        max_tokens: int | None = None,
    ) -> AsyncIterator[ChatChunk]:
        """Stream one completion: text chunks, then a final chunk with the result."""
        ...

    async def aclose(self) -> None:
        """Release network resources. Idempotent."""
        ...
