"""Typed async repositories over the SQLite schema.

Repositories are the only code that writes SQL against the tables; callers
work with the domain records in :mod:`assistant.models.conversation`.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any, cast
from uuid import uuid4

import aiosqlite

from assistant.database.engine import Database
from assistant.llm.types import ChatMessage, Role, ToolCall
from assistant.models.conversation import Session, StoredMessage
from assistant.models.note import Note


def _now_iso() -> str:
    return datetime.now(UTC).isoformat()


class SessionRepository:
    """CRUD for the ``sessions`` table."""

    def __init__(self, db: Database) -> None:
        self._db = db

    async def create(self, *, title: str = "", provider: str = "") -> Session:
        now = _now_iso()
        session_id = uuid4().hex
        await self._db.execute(
            "INSERT INTO sessions (id, title, provider, created_at, updated_at)"
            " VALUES (?, ?, ?, ?, ?)",
            (session_id, title, provider, now, now),
        )
        return Session(
            id=session_id,
            title=title,
            provider=provider,
            summary="",
            summary_through_seq=0,
            created_at=datetime.fromisoformat(now),
            updated_at=datetime.fromisoformat(now),
        )

    async def get(self, session_id: str) -> Session | None:
        row = await self._db.fetch_one("SELECT * FROM sessions WHERE id = ?", (session_id,))
        return _to_session(row) if row is not None else None

    async def latest(self) -> Session | None:
        """The most recently touched session, if any."""
        row = await self._db.fetch_one("SELECT * FROM sessions ORDER BY updated_at DESC LIMIT 1")
        return _to_session(row) if row is not None else None

    async def list_recent(self, *, limit: int = 50) -> list[Session]:
        """Most recently touched sessions first, for browsing."""
        rows = await self._db.fetch_all(
            "SELECT * FROM sessions ORDER BY updated_at DESC LIMIT ?", (limit,)
        )
        return [_to_session(row) for row in rows]

    async def rename(self, session_id: str, title: str) -> None:
        await self._db.execute(
            "UPDATE sessions SET title = ?, updated_at = ? WHERE id = ?",
            (title, _now_iso(), session_id),
        )

    async def touch(self, session_id: str) -> None:
        """Mark the session as most-recently used (drives resume order)."""
        await self._db.execute(
            "UPDATE sessions SET updated_at = ? WHERE id = ?", (_now_iso(), session_id)
        )

    async def set_summary(self, session_id: str, summary: str, *, through_seq: int) -> None:
        """Record the rolling summary and the last message seq it covers."""
        await self._db.execute(
            "UPDATE sessions SET summary = ?, summary_through_seq = ?, updated_at = ?"
            " WHERE id = ?",
            (summary, through_seq, _now_iso(), session_id),
        )

    async def list_idle_unconsolidated(self, *, before: datetime) -> list[Session]:
        """Sessions never consolidated into long-term memory, idle since *before*."""
        rows = await self._db.fetch_all(
            "SELECT * FROM sessions WHERE consolidated_at IS NULL AND updated_at < ?"
            " ORDER BY updated_at",
            (before.isoformat(),),
        )
        return [_to_session(row) for row in rows]

    async def mark_consolidated(self, session_id: str) -> None:
        """Record that this session's content now lives in long-term memory."""
        await self._db.execute(
            "UPDATE sessions SET consolidated_at = ? WHERE id = ?", (_now_iso(), session_id)
        )

    async def delete(self, session_id: str) -> None:
        """Delete a session and (via FK cascade) all its messages."""
        await self._db.execute("DELETE FROM sessions WHERE id = ?", (session_id,))


class MessageRepository:
    """CRUD for the ``messages`` table."""

    def __init__(self, db: Database) -> None:
        self._db = db

    async def add(self, session_id: str, message: ChatMessage) -> StoredMessage:
        now = _now_iso()
        message_id = uuid4().hex
        tool_calls_json = json.dumps(
            [
                {"id": call.id, "name": call.name, "arguments": dict(call.arguments)}
                for call in message.tool_calls
            ]
        )
        cursor = await self._db.execute(
            "INSERT INTO messages"
            " (id, session_id, role, content, tool_calls_json, tool_call_id, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                message_id,
                session_id,
                message.role,
                message.content,
                tool_calls_json,
                message.tool_call_id,
                now,
            ),
        )
        assert cursor.lastrowid is not None  # AUTOINCREMENT always assigns one
        return StoredMessage(
            seq=cursor.lastrowid,
            id=message_id,
            session_id=session_id,
            role=message.role,
            content=message.content,
            tool_calls=message.tool_calls,
            tool_call_id=message.tool_call_id,
            created_at=datetime.fromisoformat(now),
        )

    async def list_after(self, session_id: str, *, after_seq: int = 0) -> list[StoredMessage]:
        """Messages with ``seq > after_seq``, oldest first."""
        rows = await self._db.fetch_all(
            "SELECT * FROM messages WHERE session_id = ? AND seq > ? ORDER BY seq",
            (session_id, after_seq),
        )
        return [_to_message(row) for row in rows]

    async def count(self, session_id: str) -> int:
        row = await self._db.fetch_one(
            "SELECT COUNT(*) FROM messages WHERE session_id = ?", (session_id,)
        )
        return int(row[0]) if row is not None else 0

    async def delete(self, message_id: str) -> None:
        await self._db.execute("DELETE FROM messages WHERE id = ?", (message_id,))


class ProfileRepository:
    """Key-value store for durable facts about the user."""

    def __init__(self, db: Database) -> None:
        self._db = db

    async def get(self, key: str) -> str | None:
        row = await self._db.fetch_one("SELECT value FROM user_profile WHERE key = ?", (key,))
        return str(row["value"]) if row is not None else None

    async def set(self, key: str, value: str) -> None:
        await self._db.execute(
            "INSERT INTO user_profile (key, value, updated_at) VALUES (?, ?, ?)"
            " ON CONFLICT(key) DO UPDATE SET value = excluded.value,"
            " updated_at = excluded.updated_at",
            (key, value, _now_iso()),
        )

    async def delete(self, key: str) -> None:
        await self._db.execute("DELETE FROM user_profile WHERE key = ?", (key,))

    async def all(self) -> dict[str, str]:
        rows = await self._db.fetch_all("SELECT key, value FROM user_profile ORDER BY key")
        return {str(row["key"]): str(row["value"]) for row in rows}


class NotesRepository:
    """CRUD for the ``notes`` table (backs the notes plugin)."""

    def __init__(self, db: Database) -> None:
        self._db = db

    async def add(self, text: str) -> Note:
        now = _now_iso()
        cursor = await self._db.execute(
            "INSERT INTO notes (text, created_at, updated_at) VALUES (?, ?, ?)",
            (text, now, now),
        )
        assert cursor.lastrowid is not None  # AUTOINCREMENT always assigns one
        return Note(
            id=cursor.lastrowid,
            text=text,
            created_at=datetime.fromisoformat(now),
            updated_at=datetime.fromisoformat(now),
        )

    async def get(self, note_id: int) -> Note | None:
        row = await self._db.fetch_one("SELECT * FROM notes WHERE id = ?", (note_id,))
        return _to_note(row) if row is not None else None

    async def list_recent(self, *, limit: int = 50) -> list[Note]:
        rows = await self._db.fetch_all(
            "SELECT * FROM notes ORDER BY updated_at DESC, id DESC LIMIT ?", (limit,)
        )
        return [_to_note(row) for row in rows]

    async def update(self, note_id: int, text: str) -> bool:
        """Returns False when the note does not exist."""
        cursor = await self._db.execute(
            "UPDATE notes SET text = ?, updated_at = ? WHERE id = ?",
            (text, _now_iso(), note_id),
        )
        return cursor.rowcount > 0

    async def delete(self, note_id: int) -> bool:
        """Returns False when the note does not exist."""
        cursor = await self._db.execute("DELETE FROM notes WHERE id = ?", (note_id,))
        return cursor.rowcount > 0

    async def search(self, query: str, *, limit: int = 20) -> list[Note]:
        """Case-insensitive substring search over note text."""
        escaped = query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        rows = await self._db.fetch_all(
            "SELECT * FROM notes WHERE text LIKE ? ESCAPE '\\'"
            " ORDER BY updated_at DESC, id DESC LIMIT ?",
            (f"%{escaped}%", limit),
        )
        return [_to_note(row) for row in rows]


def _to_note(row: aiosqlite.Row) -> Note:
    return Note(
        id=int(row["id"]),
        text=str(row["text"]),
        created_at=datetime.fromisoformat(str(row["created_at"])),
        updated_at=datetime.fromisoformat(str(row["updated_at"])),
    )


def _to_session(row: aiosqlite.Row) -> Session:
    consolidated_at = row["consolidated_at"]
    return Session(
        id=str(row["id"]),
        title=str(row["title"]),
        provider=str(row["provider"]),
        summary=str(row["summary"]),
        summary_through_seq=int(row["summary_through_seq"]),
        created_at=datetime.fromisoformat(str(row["created_at"])),
        updated_at=datetime.fromisoformat(str(row["updated_at"])),
        consolidated_at=(
            datetime.fromisoformat(str(consolidated_at)) if consolidated_at is not None else None
        ),
    )


def _to_message(row: aiosqlite.Row) -> StoredMessage:
    raw_calls: list[dict[str, Any]] = json.loads(str(row["tool_calls_json"]))
    tool_calls = tuple(
        ToolCall(id=call["id"], name=call["name"], arguments=call["arguments"])
        for call in raw_calls
    )
    tool_call_id = row["tool_call_id"]
    return StoredMessage(
        seq=int(row["seq"]),
        id=str(row["id"]),
        session_id=str(row["session_id"]),
        role=cast("Role", str(row["role"])),
        content=str(row["content"]),
        tool_calls=tool_calls,
        tool_call_id=str(tool_call_id) if tool_call_id is not None else None,
        created_at=datetime.fromisoformat(str(row["created_at"])),
    )
