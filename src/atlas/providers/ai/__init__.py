"""AI provider interface: streaming completion with tool calling.

First adapter (next phase): OpenAI. Later: Anthropic, Gemini, Azure OpenAI,
OpenRouter, Ollama, LM Studio — each a module here, none visible elsewhere.

Design notes:
    * One streaming interface for everything; non-streaming is a degenerate
      stream. Tool calls arrive as chunks, exactly like text.
    * ``tools`` derive from the capability registry: an AI model's tool
      surface is a filtered view of registered capabilities, and tool-call
      output is parsed into :class:`~atlas.execution.actions.Action` objects
      — never executed directly (charter §9).
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Mapping
from enum import StrEnum
from typing import Any, Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict, Field

__all__ = [
    "AIProvider",
    "CompletionChunk",
    "CompletionRequest",
    "Message",
    "MessageRole",
    "ToolCall",
    "ToolSpec",
]


class MessageRole(StrEnum):
    """Chat roles normalized across vendors."""

    SYSTEM = "system"
    USER = "user"
    ASSISTANT = "assistant"
    TOOL = "tool"


class Message(BaseModel):
    """One normalized chat message."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    role: MessageRole
    content: str


class ToolSpec(BaseModel):
    """Tool offered to the model (rendered from a CapabilityDescriptor)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str
    description: str
    parameters_schema: Mapping[str, Any] = Field(default_factory=dict)


class ToolCall(BaseModel):
    """Tool invocation requested by the model (becomes an Action, not a call)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    call_id: str
    name: str
    arguments: Mapping[str, Any] = Field(default_factory=dict)


class CompletionRequest(BaseModel):
    """Vendor-neutral completion request."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    messages: tuple[Message, ...]
    tools: tuple[ToolSpec, ...] = ()
    model: str | None = Field(
        default=None, description="Vendor model id; None lets the router/adapter choose."
    )
    temperature: float | None = None
    max_tokens: int | None = None
    response_schema: Mapping[str, Any] | None = Field(
        default=None, description="JSON Schema for structured output, when supported."
    )


class CompletionChunk(BaseModel):
    """One streamed increment: text delta, tool call, or the final marker."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    text: str = ""
    tool_call: ToolCall | None = None
    finished: bool = False
    usage: Mapping[str, int] = Field(
        default_factory=dict, description="Token/cost accounting on the final chunk."
    )


@runtime_checkable
class AIProvider(Protocol):
    """Contract every AI provider adapter implements.

    TODO(next phase): OpenAI adapter + provider router (per-task model
    selection, failover chains, cost budgets) built against this protocol.
    """

    def complete(self, request: CompletionRequest) -> AsyncIterator[CompletionChunk]:
        """Stream the model's response; consumers may cancel the iterator."""
        ...
