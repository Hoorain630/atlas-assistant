"""Long-term semantic memory over a local ChromaDB vector store.

Design points:

- The collection stores vectors we compute via the injected
  :class:`~assistant.memory.embeddings.EmbeddingProvider` - Chroma never
  embeds anything itself, so the store stays model-agnostic.
- ``store()`` deduplicates: text nearly identical to an existing item
  updates it (importance keeps the max) instead of accumulating clones.
- ``recall()`` ranks candidates by ``0.6*similarity + 0.25*recency +
  0.15*importance`` and bumps access stats on the winners, so useful
  memories stay fresh.
- ``decay()`` deletes items whose importance, halved every
  ``half_life_days`` since last access, has fallen below ``prune_below``.
- Chroma's client is synchronous; every call runs on a worker thread.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast
from uuid import uuid4

from loguru import logger

from assistant.core.config import LongTermMemorySettings
from assistant.memory.embeddings import EmbeddingProvider
from assistant.models.memory import MEMORY_KINDS, MemoryItem, MemoryKind, RecalledMemory

_COLLECTION = "memories"

_SIMILARITY_WEIGHT = 0.6
_RECENCY_WEIGHT = 0.25
_IMPORTANCE_WEIGHT = 0.15


@dataclass(frozen=True)
class _Candidate:
    item_id: str
    text: str
    metadata: dict[str, Any]
    similarity: float


class LongTermMemory:
    """Store, retrieve, and age durable memories."""

    def __init__(
        self,
        *,
        path: Path,
        embeddings: EmbeddingProvider,
        settings: LongTermMemorySettings,
    ) -> None:
        self._path = path
        self._embeddings = embeddings
        self._settings = settings
        self._client: Any = None
        self._collection: Any = None
        self._open_lock = asyncio.Lock()

    # -- lifecycle -----------------------------------------------------------

    async def _ensure_open(self) -> None:
        if self._collection is not None:
            return
        # Serialized: concurrent PersistentClient creations for the same path
        # (e.g. background maintenance racing the first recall) corrupt
        # Chroma's shared-system registry.
        async with self._open_lock:
            if self._collection is None:
                await asyncio.to_thread(self._open_sync)

    def _open_sync(self) -> None:
        # Imported lazily: chromadb is heavy and most app runs never touch it.
        import chromadb
        from chromadb.config import Settings as ChromaSettings

        self._path.mkdir(parents=True, exist_ok=True)
        self._client = chromadb.PersistentClient(
            path=str(self._path),
            settings=ChromaSettings(anonymized_telemetry=False),
        )
        self._collection = self._client.get_or_create_collection(
            _COLLECTION, metadata={"hnsw:space": "cosine"}
        )
        logger.debug(
            "Long-term memory open at {} ({} items, embeddings={})",
            self._path,
            self._collection.count(),
            self._embeddings.name,
        )

    async def aclose(self) -> None:
        """Best-effort release of Chroma's resources. Idempotent."""
        client, self._client, self._collection = self._client, None, None
        if client is None:
            return

        def _stop() -> None:
            system = getattr(client, "_system", None)
            if system is not None:
                system.stop()
            # Chroma caches systems per path process-wide; a stopped entry
            # left behind poisons any later reopen of the same path.
            from chromadb.api.shared_system_client import SharedSystemClient

            SharedSystemClient.clear_system_cache()

        try:
            await asyncio.to_thread(_stop)
        except Exception:  # pragma: no cover - depends on chroma internals
            logger.debug("Chroma client did not stop cleanly", exc_info=True)

    # -- operations ----------------------------------------------------------

    async def store(
        self,
        *,
        text: str,
        kind: MemoryKind,
        importance: float,
        source_session_id: str | None = None,
        now: datetime | None = None,
    ) -> MemoryItem:
        """Persist one memory; near-duplicates update the existing item."""
        text = text.strip()
        if not text:
            raise ValueError("cannot store an empty memory")
        if kind not in MEMORY_KINDS:
            raise ValueError(f"unknown memory kind {kind!r}")
        importance = min(1.0, max(0.0, importance))
        moment = now or datetime.now(UTC)

        [vector] = await self._embeddings.embed([text])
        await self._ensure_open()

        nearest = await asyncio.to_thread(self._nearest_sync, vector)
        if nearest is not None and nearest.similarity >= self._settings.dedupe_similarity:
            metadata = dict(nearest.metadata)
            metadata["importance"] = max(float(metadata["importance"]), importance)
            metadata["last_accessed_at"] = moment.isoformat()
            metadata["access_count"] = int(metadata["access_count"]) + 1
            await asyncio.to_thread(
                lambda: self._collection.update(ids=[nearest.item_id], metadatas=[metadata])
            )
            logger.debug(
                "Memory dedupe: refreshed {} instead of storing near-clone", nearest.item_id
            )
            return _to_item(nearest.item_id, nearest.text, metadata)

        item_id = uuid4().hex
        metadata = {
            "kind": kind,
            "importance": importance,
            "created_at": moment.isoformat(),
            "last_accessed_at": moment.isoformat(),
            "access_count": 0,
            "source_session_id": source_session_id or "",
            "embeddings": self._embeddings.name,
        }
        await asyncio.to_thread(
            lambda: self._collection.add(
                ids=[item_id], embeddings=[vector], documents=[text], metadatas=[metadata]
            )
        )
        return _to_item(item_id, text, metadata)

    async def recall(
        self,
        query: str,
        *,
        limit: int | None = None,
        now: datetime | None = None,
    ) -> list[RecalledMemory]:
        """The most relevant memories for *query*, best first."""
        query = query.strip()
        if not query:
            return []
        limit = limit or self._settings.recall_limit
        moment = now or datetime.now(UTC)

        await self._ensure_open()
        total = await asyncio.to_thread(lambda: int(self._collection.count()))
        if total == 0:
            return []

        [vector] = await self._embeddings.embed([query])
        pool = min(total, max(limit * 3, limit))
        candidates = await asyncio.to_thread(self._query_sync, vector, pool)

        ranked: list[RecalledMemory] = []
        for candidate in candidates:
            if candidate.similarity < self._settings.min_similarity:
                continue
            item = _to_item(candidate.item_id, candidate.text, candidate.metadata)
            recency = _recency_factor(
                item.last_accessed_at, moment, self._settings.half_life_days
            )
            score = (
                _SIMILARITY_WEIGHT * candidate.similarity
                + _RECENCY_WEIGHT * recency
                + _IMPORTANCE_WEIGHT * item.importance
            )
            ranked.append(
                RecalledMemory(item=item, similarity=candidate.similarity, score=score)
            )
        ranked.sort(key=lambda recalled: recalled.score, reverse=True)
        winners = ranked[:limit]

        if winners:
            await asyncio.to_thread(self._bump_access_sync, winners, moment)
        return winners

    async def decay(self, *, now: datetime | None = None) -> int:
        """Delete stale, low-importance items; returns how many were pruned."""
        moment = now or datetime.now(UTC)
        await self._ensure_open()

        def _collect() -> list[str]:
            result = self._collection.get(include=["metadatas"])
            doomed: list[str] = []
            for item_id, metadata in zip(result["ids"], result["metadatas"], strict=True):
                last_accessed = datetime.fromisoformat(str(metadata["last_accessed_at"]))
                factor = _recency_factor(last_accessed, moment, self._settings.half_life_days)
                if float(metadata["importance"]) * factor < self._settings.prune_below:
                    doomed.append(str(item_id))
            return doomed

        doomed = await asyncio.to_thread(_collect)
        if doomed:
            await asyncio.to_thread(lambda: self._collection.delete(ids=doomed))
            logger.info("Memory decay pruned {} stale low-importance items", len(doomed))
        return len(doomed)

    async def count(self) -> int:
        await self._ensure_open()
        return await asyncio.to_thread(lambda: int(self._collection.count()))

    async def list_all(self, *, limit: int = 200) -> list[MemoryItem]:
        """All stored memories (most recently accessed first), for browsing."""
        await self._ensure_open()

        def _collect() -> list[MemoryItem]:
            result = self._collection.get(include=["documents", "metadatas"])
            items = [
                _to_item(str(item_id), str(document), dict(metadata))
                for item_id, document, metadata in zip(
                    result["ids"], result["documents"], result["metadatas"], strict=True
                )
            ]
            items.sort(key=lambda item: item.last_accessed_at, reverse=True)
            return items[:limit]

        return await asyncio.to_thread(_collect)

    async def delete(self, item_id: str) -> bool:
        """Delete one memory by id; returns whether it existed."""
        await self._ensure_open()

        def _delete() -> bool:
            existing = self._collection.get(ids=[item_id])
            if not existing["ids"]:
                return False
            self._collection.delete(ids=[item_id])
            return True

        return await asyncio.to_thread(_delete)

    # -- sync helpers (run on worker threads) --------------------------------

    def _nearest_sync(self, vector: list[float]) -> _Candidate | None:
        if int(self._collection.count()) == 0:
            return None
        candidates = self._query_sync(vector, 1)
        return candidates[0] if candidates else None

    def _query_sync(self, vector: list[float], n_results: int) -> list[_Candidate]:
        result = self._collection.query(
            query_embeddings=[vector],
            n_results=n_results,
            include=["documents", "metadatas", "distances"],
        )
        candidates: list[_Candidate] = []
        for item_id, document, metadata, distance in zip(
            result["ids"][0],
            result["documents"][0],
            result["metadatas"][0],
            result["distances"][0],
            strict=True,
        ):
            candidates.append(
                _Candidate(
                    item_id=str(item_id),
                    text=str(document),
                    metadata=dict(metadata),
                    similarity=1.0 - float(distance),
                )
            )
        return candidates

    def _bump_access_sync(self, winners: list[RecalledMemory], moment: datetime) -> None:
        ids: list[str] = []
        metadatas: list[dict[str, Any]] = []
        for recalled in winners:
            item = recalled.item
            ids.append(item.id)
            metadatas.append(
                {
                    "kind": item.kind,
                    "importance": item.importance,
                    "created_at": item.created_at.isoformat(),
                    "last_accessed_at": moment.isoformat(),
                    "access_count": item.access_count + 1,
                    "source_session_id": item.source_session_id or "",
                    "embeddings": self._embeddings.name,
                }
            )
        self._collection.update(ids=ids, metadatas=metadatas)


def _recency_factor(last_accessed: datetime, now: datetime, half_life_days: float) -> float:
    """1.0 when just accessed, halving every *half_life_days* of neglect."""
    age_days = max(0.0, (now - last_accessed).total_seconds() / 86_400.0)
    return float(0.5 ** (age_days / half_life_days))


def _to_item(item_id: str, text: str, metadata: dict[str, Any]) -> MemoryItem:
    source = str(metadata.get("source_session_id") or "")
    return MemoryItem(
        id=item_id,
        text=text,
        kind=cast("MemoryKind", str(metadata["kind"])),
        importance=float(metadata["importance"]),
        created_at=datetime.fromisoformat(str(metadata["created_at"])),
        last_accessed_at=datetime.fromisoformat(str(metadata["last_accessed_at"])),
        access_count=int(metadata["access_count"]),
        source_session_id=source or None,
    )
