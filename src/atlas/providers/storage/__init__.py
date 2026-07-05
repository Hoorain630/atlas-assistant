"""Storage provider interfaces: vector store for semantic memory and RAG.

First adapter (next phase): **ChromaDB** (charter-mandated), installed via
``uv sync --extra vector``. The relational side stays on the existing
``atlas.database`` SQLite engine; this package abstracts *vector* storage
so the memory subsystem never imports a vector-database SDK directly.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict, Field

__all__ = ["QueryMatch", "VectorRecord", "VectorStoreProvider"]


class VectorRecord(BaseModel):
    """One stored document with optional pre-computed embedding."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    record_id: str
    document: str
    embedding: tuple[float, ...] | None = Field(
        default=None, description="None lets the store/embedder compute it."
    )
    metadata: Mapping[str, str] = Field(default_factory=dict)


class QueryMatch(BaseModel):
    """One retrieval hit."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    record: VectorRecord
    score: float


@runtime_checkable
class VectorStoreProvider(Protocol):
    """Contract every vector-store adapter implements."""

    async def upsert(self, collection: str, records: Sequence[VectorRecord]) -> None:
        """Insert or update records in ``collection``."""
        ...

    async def query(self, collection: str, text: str, top_k: int = 5) -> Sequence[QueryMatch]:
        """Return the ``top_k`` most similar records for ``text``."""
        ...

    async def delete(self, collection: str, record_ids: Sequence[str]) -> None:
        """Remove records (memory 'forget' operations must be immediate)."""
        ...
