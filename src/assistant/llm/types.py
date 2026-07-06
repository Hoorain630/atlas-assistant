"""Normalized chat types shared by every provider adapter.

Nothing above the adapter layer ever sees a vendor SDK object; adapters
translate to and from these types. All types are immutable.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Literal

Role = Literal["system", "user", "assistant", "tool"]

FinishReason = Literal["stop", "tool_calls", "max_tokens", "other"]
"""Why generation ended, normalized across providers.

``stop``: natural end. ``tool_calls``: the model wants tools executed.
``max_tokens``: output cap hit (the reply is truncated). ``other``: any
provider-specific reason without a normalized equivalent.
"""


@dataclass(frozen=True, kw_only=True)
class ToolSpec:
    """A tool the model may call.

    ``parameters`` is a JSON Schema object (``{"type": "object", ...}``);
    adapters translate it to each provider's wire format.
    """

    name: str
    description: str
    parameters: Mapping[str, Any]


@dataclass(frozen=True, kw_only=True)
class ToolCall:
    """A tool invocation requested by the model, with parsed arguments."""

    id: str
    name: str
    arguments: Mapping[str, Any]


@dataclass(frozen=True, kw_only=True)
class ChatMessage:
    """One turn of a conversation in provider-neutral form."""

    role: Role
    content: str = ""
    tool_calls: tuple[ToolCall, ...] = ()
    tool_call_id: str | None = None  # required when role == "tool"

    @classmethod
    def system(cls, content: str) -> ChatMessage:
        return cls(role="system", content=content)

    @classmethod
    def user(cls, content: str) -> ChatMessage:
        return cls(role="user", content=content)

    @classmethod
    def assistant(cls, content: str, *, tool_calls: tuple[ToolCall, ...] = ()) -> ChatMessage:
        return cls(role="assistant", content=content, tool_calls=tool_calls)

    @classmethod
    def tool_result(cls, tool_call_id: str, content: str) -> ChatMessage:
        """The outcome of executing one :class:`ToolCall`."""
        return cls(role="tool", content=content, tool_call_id=tool_call_id)


@dataclass(frozen=True, kw_only=True)
class Usage:
    """Token accounting for one request."""

    input_tokens: int = 0
    output_tokens: int = 0

    @property
    def total_tokens(self) -> int:
        return self.input_tokens + self.output_tokens


@dataclass(frozen=True, kw_only=True)
class ChatResult:
    """The complete outcome of one generation."""

    message: ChatMessage
    model: str
    provider: str
    finish_reason: FinishReason
    usage: Usage


@dataclass(frozen=True, kw_only=True)
class ChatChunk:
    """One increment of a streamed response.

    Intermediate chunks carry ``text``; the final chunk carries ``result``
    (with the fully assembled message, tool calls, and usage).
    """

    text: str = ""
    result: ChatResult | None = None

    @property
    def finished(self) -> bool:
        return self.result is not None
