"""Consolidation job tests: idle sessions become durable memories."""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from conftest import FakeEmbeddings

from assistant.core.config import LongTermMemorySettings
from assistant.database.engine import Database
from assistant.database.repositories import MessageRepository, SessionRepository
from assistant.llm.types import ChatMessage
from assistant.memory.consolidator import (
    Consolidator,
    ExtractedItem,
    parse_extracted_items,
)
from assistant.memory.long_term import LongTermMemory

FUTURE = datetime.now(UTC) + timedelta(hours=1)


@pytest.fixture
async def db(tmp_path: Path) -> AsyncIterator[Database]:
    database = Database(tmp_path / "consolidate.db")
    await database.open()
    yield database
    await database.close()


@pytest.fixture
async def long_term(tmp_path: Path) -> AsyncIterator[LongTermMemory]:
    store = LongTermMemory(
        path=tmp_path / "chroma",
        embeddings=FakeEmbeddings(),
        settings=LongTermMemorySettings(min_similarity=0.1),
    )
    yield store
    await store.aclose()


def _consolidator(
    db: Database, long_term: LongTermMemory, extractor: object
) -> Consolidator:
    return Consolidator(
        sessions=SessionRepository(db),
        messages=MessageRepository(db),
        long_term=long_term,
        settings=LongTermMemorySettings(consolidate_after_idle_minutes=0),
        extractor=extractor,  # type: ignore[arg-type]
    )


async def _seed_session(db: Database, *turns: ChatMessage) -> str:
    sessions, messages = SessionRepository(db), MessageRepository(db)
    session = await sessions.create(title="seed")
    for turn in turns:
        await messages.add(session.id, turn)
    return session.id


async def test_idle_session_becomes_memories_and_is_marked(
    db: Database, long_term: LongTermMemory
) -> None:
    transcripts: list[str] = []

    async def extractor(transcript: str) -> list[ExtractedItem]:
        transcripts.append(transcript)
        return [
            ExtractedItem(text="the user prefers coffee", kind="preference", importance=0.8),
            ExtractedItem(text="the user is building Atlas", kind="project", importance=0.9),
        ]

    session_id = await _seed_session(
        db,
        ChatMessage.user("I always drink coffee while working on Atlas"),
        ChatMessage.assistant("Noted - coffee it is."),
    )
    consolidator = _consolidator(db, long_term, extractor)

    stored = await consolidator.run_once(now=FUTURE)

    assert stored == 2
    assert await long_term.count() == 2
    assert "user: I always drink coffee" in transcripts[0]

    marked = await SessionRepository(db).get(session_id)
    assert marked is not None and marked.consolidated_at is not None

    # The stored memories are actually retrievable.
    recalled = await long_term.recall("coffee")
    assert any("coffee" in r.item.text for r in recalled)

    # Second run: nothing eligible remains.
    assert await consolidator.run_once(now=FUTURE) == 0


async def test_active_and_excluded_sessions_are_skipped(
    db: Database, long_term: LongTermMemory
) -> None:
    async def extractor(transcript: str) -> list[ExtractedItem]:
        return [ExtractedItem(text="anything", kind="fact", importance=0.5)]

    session_id = await _seed_session(
        db, ChatMessage.user("hello"), ChatMessage.assistant("hi")
    )
    consolidator = _consolidator(db, long_term, extractor)

    # Excluded (e.g. the session currently open in the REPL).
    assert await consolidator.run_once(now=FUTURE, exclude_ids={session_id}) == 0
    session = await SessionRepository(db).get(session_id)
    assert session is not None and session.consolidated_at is None

    # Not yet idle: cutoff earlier than the session's updated_at.
    past = datetime.now(UTC) - timedelta(hours=1)
    assert await consolidator.run_once(now=past) == 0


async def test_extraction_failure_leaves_session_for_retry(
    db: Database, long_term: LongTermMemory
) -> None:
    async def exploding(transcript: str) -> list[ExtractedItem]:
        raise RuntimeError("llm down")

    session_id = await _seed_session(
        db, ChatMessage.user("remember this"), ChatMessage.assistant("ok")
    )
    consolidator = _consolidator(db, long_term, exploding)

    assert await consolidator.run_once(now=FUTURE) == 0
    session = await SessionRepository(db).get(session_id)
    assert session is not None and session.consolidated_at is None  # retried later
    assert await long_term.count() == 0


async def test_trivial_sessions_are_marked_without_extraction(
    db: Database, long_term: LongTermMemory
) -> None:
    calls: list[str] = []

    async def extractor(transcript: str) -> list[ExtractedItem]:
        calls.append(transcript)
        return []

    session_id = await _seed_session(db, ChatMessage.user("hi"))  # one thin turn
    consolidator = _consolidator(db, long_term, extractor)

    assert await consolidator.run_once(now=FUTURE) == 0
    assert calls == []  # extractor never invoked
    session = await SessionRepository(db).get(session_id)
    assert session is not None and session.consolidated_at is not None


def test_parse_extracted_items_tolerates_fences_and_junk() -> None:
    raw = """```json
    [
      {"kind": "preference", "text": "likes coffee", "importance": 0.7},
      {"kind": "vibe", "text": "invalid kind"},
      {"kind": "task", "text": "", "importance": 0.5},
      {"kind": "goal", "text": "ship Atlas v1", "importance": 2.5},
      "not an object"
    ]
    ```"""

    items = parse_extracted_items(raw)

    assert len(items) == 2
    assert items[0] == ExtractedItem(text="likes coffee", kind="preference", importance=0.7)
    assert items[1].kind == "goal"
    assert items[1].importance == 1.0  # clamped


@pytest.mark.parametrize("raw", ["not json at all", '{"kind": "fact"}', "42"])
def test_parse_extracted_items_rejects_non_arrays(raw: str) -> None:
    with pytest.raises(ValueError):
        parse_extracted_items(raw)
