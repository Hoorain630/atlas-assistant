"""Repository tests against a temporary SQLite file (auto-cleaned by pytest)."""

from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path

import pytest

from assistant.core.errors import DatabaseError
from assistant.database.engine import Database
from assistant.database.migrations import MIGRATIONS
from assistant.database.repositories import (
    MessageRepository,
    ProfileRepository,
    SessionRepository,
)
from assistant.llm.types import ChatMessage, ToolCall


@pytest.fixture
async def db(tmp_path: Path) -> AsyncIterator[Database]:
    database = Database(tmp_path / "test.db")
    await database.open()
    yield database
    await database.close()


async def test_migrations_apply_and_reopen_is_idempotent(tmp_path: Path) -> None:
    database = Database(tmp_path / "m.db")
    await database.open()
    row = await database.fetch_one("PRAGMA user_version")
    assert row is not None and int(row[0]) == len(MIGRATIONS)
    await database.close()

    # Second open must not re-apply anything or error.
    await database.open()
    row = await database.fetch_one("PRAGMA user_version")
    assert row is not None and int(row[0]) == len(MIGRATIONS)
    await database.close()


async def test_newer_schema_than_build_is_refused(tmp_path: Path) -> None:
    database = Database(tmp_path / "future.db")
    await database.open()
    await database.execute(f"PRAGMA user_version = {len(MIGRATIONS) + 5}")
    await database.close()

    with pytest.raises(DatabaseError, match="newer"):
        await database.open()
    await database.close()


async def test_session_crud_and_latest(db: Database) -> None:
    sessions = SessionRepository(db)

    first = await sessions.create(title="first", provider="gemini")
    second = await sessions.create(title="second", provider="ollama")

    fetched = await sessions.get(first.id)
    assert fetched is not None
    assert fetched.title == "first"
    assert fetched.provider == "gemini"
    assert fetched.summary == ""
    assert fetched.summary_through_seq == 0

    latest = await sessions.latest()
    assert latest is not None and latest.id == second.id

    await sessions.touch(first.id)
    latest = await sessions.latest()
    assert latest is not None and latest.id == first.id

    await sessions.rename(first.id, "renamed")
    await sessions.set_summary(first.id, "a summary", through_seq=7)
    fetched = await sessions.get(first.id)
    assert fetched is not None
    assert fetched.title == "renamed"
    assert fetched.summary == "a summary"
    assert fetched.summary_through_seq == 7

    await sessions.delete(first.id)
    assert await sessions.get(first.id) is None


async def test_message_roundtrip_including_tool_calls(db: Database) -> None:
    sessions = SessionRepository(db)
    messages = MessageRepository(db)
    session = await sessions.create()

    await messages.add(session.id, ChatMessage.user("What time is it?"))
    call = ToolCall(id="call-1", name="get_time", arguments={"timezone": "UTC"})
    await messages.add(session.id, ChatMessage.assistant("Checking.", tool_calls=(call,)))
    await messages.add(session.id, ChatMessage.tool_result("call-1", "12:00"))

    stored = await messages.list_after(session.id)
    assert [m.role for m in stored] == ["user", "assistant", "tool"]
    assert stored[0].seq < stored[1].seq < stored[2].seq

    # Tool payloads survive the JSON round-trip exactly.
    assistant_turn = stored[1].to_chat()
    assert assistant_turn.tool_calls == (call,)
    tool_turn = stored[2].to_chat()
    assert tool_turn.tool_call_id == "call-1"
    assert tool_turn.content == "12:00"

    assert await messages.count(session.id) == 3
    assert await messages.list_after(session.id, after_seq=stored[1].seq) == [stored[2]]

    await messages.delete(stored[2].id)
    assert await messages.count(session.id) == 2


async def test_deleting_a_session_cascades_to_messages(db: Database) -> None:
    sessions = SessionRepository(db)
    messages = MessageRepository(db)
    session = await sessions.create()
    await messages.add(session.id, ChatMessage.user("hello"))

    await sessions.delete(session.id)

    assert await messages.count(session.id) == 0


async def test_profile_upsert_and_listing(db: Database) -> None:
    profile = ProfileRepository(db)

    assert await profile.get("display_name") is None
    await profile.set("display_name", "Hoorain")
    await profile.set("locale", "en-US")
    await profile.set("display_name", "Hoorain S.")  # upsert overwrites

    assert await profile.get("display_name") == "Hoorain S."
    assert await profile.all() == {"display_name": "Hoorain S.", "locale": "en-US"}

    await profile.delete("locale")
    assert await profile.get("locale") is None
