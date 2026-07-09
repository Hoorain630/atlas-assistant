"""Domain records for persisted conversations."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from assistant.llm.types import ChatMessage, Role, ToolCall


@dataclass(frozen=True, kw_only=True)
class Session:
    """One conversation, as stored in the ``sessions`` table.

    ``summary`` compresses turns older than ``summary_through_seq``; the full
    transcript always remains in ``messages`` - compaction only shrinks what
    is sent to the model, never what is stored.
    """

    id: str
    title: str
    provider: str
    summary: str
    summary_through_seq: int
    created_at: datetime
    updated_at: datetime
    consolidated_at: datetime | None = None
    """When this session was condensed into long-term memory (None = not yet)."""


@dataclass(frozen=True, kw_only=True)
class StoredMessage:
    """One persisted turn, as stored in the ``messages`` table."""

    seq: int
    id: str
    session_id: str
    role: Role
    content: str
    tool_calls: tuple[ToolCall, ...] = ()
    tool_call_id: str | None = None
    created_at: datetime

    def to_chat(self) -> ChatMessage:
        """The provider-neutral view sent to the LLM layer."""
        return ChatMessage(
            role=self.role,
            content=self.content,
            tool_calls=self.tool_calls,
            tool_call_id=self.tool_call_id,
        )
