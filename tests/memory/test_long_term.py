"""Long-term memory tests: full embed -> store -> retrieve round trip.

Runs against a real ChromaDB PersistentClient in a pytest temp directory,
with deterministic fake embeddings (no model download, no network).
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from conftest import FakeEmbeddings

from assistant.core.config import LongTermMemorySettings
from assistant.memory.long_term import LongTermMemory

NOW = datetime(2026, 7, 7, 12, 0, 0, tzinfo=UTC)


@pytest.fixture
async def memory(tmp_path: Path) -> AsyncIterator[LongTermMemory]:
    store = LongTermMemory(
        path=tmp_path / "chroma",
        embeddings=FakeEmbeddings(),
        settings=LongTermMemorySettings(min_similarity=0.1),
    )
    yield store
    await store.aclose()


async def test_embed_store_retrieve_round_trip(memory: LongTermMemory) -> None:
    await memory.store(
        text="the user prefers coffee over tea in the morning",
        kind="preference",
        importance=0.8,
        source_session_id="sess-1",
        now=NOW,
    )
    await memory.store(
        text="the user is building the Atlas desktop assistant project",
        kind="project",
        importance=0.9,
        now=NOW,
    )
    await memory.store(
        text="the user lives in a rainy city",
        kind="fact",
        importance=0.4,
        now=NOW,
    )
    assert await memory.count() == 3

    recalled = await memory.recall("what coffee does the user like", now=NOW)

    assert recalled, "expected at least one recalled memory"
    top = recalled[0]
    assert "coffee" in top.item.text
    assert top.item.kind == "preference"
    assert top.item.source_session_id == "sess-1"
    assert 0.0 < top.similarity <= 1.0
    assert top.score > 0.0


async def test_recall_bumps_access_stats(memory: LongTermMemory) -> None:
    await memory.store(text="the user likes coffee", kind="preference", importance=0.5, now=NOW)

    first = await memory.recall("coffee", now=NOW)
    assert first[0].item.access_count == 0  # stats reflect the state at recall time

    later = NOW + timedelta(days=1)
    second = await memory.recall("coffee", now=later)
    assert second[0].item.access_count == 1
    assert second[0].item.last_accessed_at == NOW  # bumped by the first recall


async def test_recall_filters_unrelated_memories(memory: LongTermMemory) -> None:
    await memory.store(text="the user likes coffee", kind="preference", importance=0.9, now=NOW)

    assert await memory.recall("zebra quantum harmonica", now=NOW) == []


async def test_store_deduplicates_near_identical_text(memory: LongTermMemory) -> None:
    original = await memory.store(
        text="the user prefers coffee over tea", kind="preference", importance=0.4, now=NOW
    )
    updated = await memory.store(
        text="the user prefers coffee over tea",  # identical wording
        kind="preference",
        importance=0.7,
        now=NOW + timedelta(days=1),
    )

    assert await memory.count() == 1
    assert updated.id == original.id
    assert updated.importance == 0.7  # keeps the max
    assert updated.last_accessed_at > original.last_accessed_at


async def test_recency_and_importance_break_similarity_ties(tmp_path: Path) -> None:
    store = LongTermMemory(
        path=tmp_path / "chroma",
        embeddings=FakeEmbeddings(),
        settings=LongTermMemorySettings(min_similarity=0.1, half_life_days=30),
    )
    try:
        # Same word overlap with the query; only freshness/importance differ.
        await store.store(
            text="meeting notes about coffee",
            kind="fact",
            importance=0.2,
            now=NOW - timedelta(days=120),
        )
        await store.store(
            text="strong opinions about coffee",
            kind="preference",
            importance=0.9,
            now=NOW,
        )

        recalled = await store.recall("coffee", now=NOW)

        assert len(recalled) == 2
        assert recalled[0].item.text == "strong opinions about coffee"
        assert recalled[0].score > recalled[1].score
    finally:
        await store.aclose()


async def test_decay_prunes_stale_low_importance_items(tmp_path: Path) -> None:
    store = LongTermMemory(
        path=tmp_path / "chroma",
        embeddings=FakeEmbeddings(),
        settings=LongTermMemorySettings(half_life_days=30, prune_below=0.2),
    )
    try:
        # importance 0.3, 90 days stale -> 0.3 * 0.5^3 = 0.0375 < 0.2 -> pruned
        await store.store(
            text="the user once mentioned a bus schedule",
            kind="fact",
            importance=0.3,
            now=NOW - timedelta(days=90),
        )
        # importance 0.9, 60 days stale -> 0.9 * 0.25 = 0.225 >= 0.2 -> kept
        await store.store(
            text="the user's company builds client software",
            kind="fact",
            importance=0.9,
            now=NOW - timedelta(days=60),
        )
        # fresh and low importance -> 0.3 * ~1.0 -> kept
        await store.store(
            text="the user asked about the weather today",
            kind="fact",
            importance=0.3,
            now=NOW,
        )

        pruned = await store.decay(now=NOW)

        assert pruned == 1
        assert await store.count() == 2
        remaining = await store.recall("user", now=NOW, limit=10)
        texts = {r.item.text for r in remaining}
        assert "the user once mentioned a bus schedule" not in texts
    finally:
        await store.aclose()


async def test_concurrent_first_use_does_not_race_the_lazy_open(tmp_path: Path) -> None:
    """Regression: maintenance and the first recall used to open Chroma twice."""
    store = LongTermMemory(
        path=tmp_path / "chroma",
        embeddings=FakeEmbeddings(),
        settings=LongTermMemorySettings(min_similarity=0.1),
    )
    try:
        results = await asyncio.gather(
            store.recall("coffee", now=NOW),
            store.decay(now=NOW),
            store.count(),
        )
        assert results == [[], 0, 0]
    finally:
        await store.aclose()


async def test_reopen_same_path_after_close(tmp_path: Path) -> None:
    """Regression: a closed store must not poison Chroma's in-process cache."""
    path = tmp_path / "chroma"
    first = LongTermMemory(
        path=path, embeddings=FakeEmbeddings(), settings=LongTermMemorySettings()
    )
    await first.store(text="the user likes coffee", kind="preference", importance=0.9, now=NOW)
    await first.aclose()

    second = LongTermMemory(
        path=path, embeddings=FakeEmbeddings(), settings=LongTermMemorySettings()
    )
    try:
        assert await second.count() == 1
    finally:
        await second.aclose()


async def test_store_rejects_empty_text_and_bad_kind(memory: LongTermMemory) -> None:
    with pytest.raises(ValueError, match="empty"):
        await memory.store(text="   ", kind="fact", importance=0.5)
    with pytest.raises(ValueError, match="kind"):
        await memory.store(text="something", kind="vibe", importance=0.5)  # type: ignore[arg-type]
