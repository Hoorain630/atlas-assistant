"""Events the LLM layer publishes on the core event bus."""

from __future__ import annotations

from dataclasses import dataclass

from assistant.core.events import Event


@dataclass(frozen=True, kw_only=True)
class LLMRequestCompleted(Event):
    """A generation finished successfully (streamed or not)."""

    provider: str
    model: str
    latency_ms: int
    input_tokens: int
    output_tokens: int
    streamed: bool


@dataclass(frozen=True, kw_only=True)
class LLMRequestFailed(Event):
    """A generation failed after leaving the adapter."""

    provider: str
    model: str
    error: str
    retryable: bool
