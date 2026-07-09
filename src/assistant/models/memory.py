"""Domain records for long-term semantic memory."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Literal

MemoryKind = Literal["fact", "preference", "project", "task", "goal"]

MEMORY_KINDS: frozenset[str] = frozenset(("fact", "preference", "project", "task", "goal"))


@dataclass(frozen=True, kw_only=True)
class MemoryItem:
    """One durable memory stored in the vector store."""

    id: str
    text: str
    kind: MemoryKind
    importance: float  # 0.0 .. 1.0
    created_at: datetime
    last_accessed_at: datetime
    access_count: int
    source_session_id: str | None = None


@dataclass(frozen=True, kw_only=True)
class RecalledMemory:
    """A memory returned by retrieval, with its ranking signals."""

    item: MemoryItem
    similarity: float  # cosine similarity to the query, 0..1
    score: float  # combined similarity/recency/importance rank
