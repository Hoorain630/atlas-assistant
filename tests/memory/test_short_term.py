"""ShortTermMemory tests against a temporary SQLite file."""

from __future__ import annotations

from collections.abc import AsyncIterator, Sequence
from pathlib import Path

import pytest

from assistant.core.config import MemorySettings
from assistant.database.engine import Database
from assistant.database.repositories import MessageRepository, SessionRepository
from assistant.llm.types import ChatMessage
from assistant.memory.short_term import ShortTermMemory
from assistant.memory.tokens import estimate_message_tokens, estimate_text_tokens
from assistant.models.conversation import Session


@pytest.fixture
async def db(tmp_path: Path) -> AsyncIterator[Database]:
    database = Database(tmp_path / "memory.db")
    await database.open()
    yield database
    await database.close()


@pytest.fixture
def repos(db: Database) -> tuple[SessionRepository, MessageRepository]:
    return SessionRepository(db), MessageRepository(db)


async def _make_memory(
    repos: tuple[SessionRepository, MessageRepository],
    *,
    settings: MemorySettings | None = None,
    summarizer=None,  # type: ignore[no-untyped-def]
) -> tuple[ShortTermMemory, Session]:
    sessions, messages = repos
    session = await sessions.create(title="t")
    memory = await ShortTermMemory.load(
        session=session,
        sessions=sessions,
        messages=messages,
        settings=settings or MemorySettings(),
        summarizer=summarizer,
    )
    return memory, session


def test_token_estimates_are_sane() -> None:
    assert estimate_text_tokens("") == 0
    assert estimate_text_tokens("word") == 1
    assert estimate_text_tokens("x" * 400) == 100
    message = ChatMessage.user("x" * 400)
    assert estimate_message_tokens(message) > estimate_text_tokens("x" * 400)


async def test_context_orders_system_summary_then_window(
    repos: tuple[SessionRepository, MessageRepository],
) -> None:
    sessions, messages = repos
    session = await sessions.create()
    await messages.add(session.id, ChatMessage.user("hi"))
    await sessions.set_summary(session.id, "old stuff happened", through_seq=0)
    reloaded = await sessions.get(session.id)
    assert reloaded is not None

    memory = await ShortTermMemory.load(
        session=reloaded, sessions=sessions, messages=messages, settings=MemorySettings()
    )
    context = memory.context("SYSTEM")

    assert context[0].role == "system" and context[0].content == "SYSTEM"
    assert context[1].role == "system" and "old stuff happened" in context[1].content
    assert context[2].role == "user" and context[2].content == "hi"


async def test_remember_persists_and_resume_reloads(
    repos: tuple[SessionRepository, MessageRepository],
) -> None:
    memory, session = await _make_memory(repos)
    await memory.remember(ChatMessage.user("one"))
    await memory.remember(ChatMessage.assistant("two"))
    await memory.remember(ChatMessage.user("three"))

    # Simulate a restart: reload from storage.
    sessions, messages = repos
    reloaded_session = await sessions.get(session.id)
    assert reloaded_session is not None
    resumed = await ShortTermMemory.load(
        session=reloaded_session,
        sessions=sessions,
        messages=messages,
        settings=MemorySettings(),
    )

    contents = [m.content for m in resumed.context("S")[1:]]
    assert contents == ["one", "two", "three"]
    assert resumed.has_history


async def test_compact_is_a_noop_under_budget(
    repos: tuple[SessionRepository, MessageRepository],
) -> None:
    memory, _ = await _make_memory(repos)
    await memory.remember(ChatMessage.user("short"))
    assert await memory.compact() is False
    assert memory.message_count == 1


async def test_compact_summarizes_advances_watermark_and_resumes_clean(
    repos: tuple[SessionRepository, MessageRepository],
) -> None:
    calls: list[tuple[str, int]] = []

    async def summarizer(existing: str, dropped: Sequence[ChatMessage]) -> str:
        calls.append((existing, len(dropped)))
        return "SUMMARY-V" + str(len(calls))

    settings = MemorySettings(max_context_tokens=256, min_recent_messages=2)
    memory, session = await _make_memory(repos, settings=settings, summarizer=summarizer)

    for index in range(8):
        await memory.remember(ChatMessage.user(f"turn {index}: " + "x" * 400))

    assert await memory.compact() is True
    assert calls, "summarizer must be invoked on overflow"
    assert memory.message_count >= settings.min_recent_messages
    kept_in_window = memory.message_count

    sessions, messages = repos
    stored_session = await sessions.get(session.id)
    assert stored_session is not None
    assert stored_session.summary == "SUMMARY-V1"
    assert stored_session.summary_through_seq > 0
    # Compaction must never delete transcript rows.
    assert await messages.count(session.id) == 8

    # Resume reloads only the un-summarized tail, plus the summary.
    resumed = await ShortTermMemory.load(
        session=stored_session, sessions=sessions, messages=messages, settings=settings
    )
    assert resumed.message_count == kept_in_window
    context = resumed.context("S")
    assert "SUMMARY-V1" in context[1].content


async def test_summarizer_failure_falls_back_without_losing_turns(
    repos: tuple[SessionRepository, MessageRepository],
) -> None:
    async def exploding(existing: str, dropped: Sequence[ChatMessage]) -> str:
        raise RuntimeError("llm down")

    settings = MemorySettings(max_context_tokens=256, min_recent_messages=1)
    memory, session = await _make_memory(repos, settings=settings, summarizer=exploding)

    await memory.remember(ChatMessage.user("the secret code is 1234 " + "x" * 600))
    await memory.remember(ChatMessage.assistant("noted " + "y" * 600))
    await memory.remember(ChatMessage.user("z" * 600))

    assert await memory.compact() is True

    sessions, _ = repos
    stored = await sessions.get(session.id)
    assert stored is not None
    assert "user: the secret code is 1234" in stored.summary  # fallback notes
    assert stored.summary_through_seq > 0


async def test_forget_last_removes_from_window_and_storage(
    repos: tuple[SessionRepository, MessageRepository],
) -> None:
    memory, session = await _make_memory(repos)
    await memory.remember(ChatMessage.user("keep me"))
    await memory.remember(ChatMessage.user("drop me"))

    await memory.forget_last()

    _, messages = repos
    stored = await messages.list_after(session.id)
    assert [m.content for m in stored] == ["keep me"]
    assert memory.message_count == 1

    # Forgetting on an empty window is a harmless no-op.
    await memory.forget_last()
    await memory.forget_last()
    assert await messages.count(session.id) == 0
