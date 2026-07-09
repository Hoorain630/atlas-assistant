"""Repositories for the productivity tables (Phase-3 database)."""

from __future__ import annotations

from datetime import UTC, datetime

import aiosqlite

from assistant.database.engine import Database
from assistant.productivity.models import (
    CalendarEvent,
    ClipEntry,
    Priority,
    Recurrence,
    ScheduledEvent,
    ScheduleKind,
    Todo,
)


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _dt(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None


class CalendarRepository:
    """Local-first calendar events.

    A future Google Calendar plugin would sync against this same store (push
    local events up, pull remote events in as rows here) - keeping the rest of
    the app calendar-source-agnostic. That integration is not built yet.
    """

    def __init__(self, db: Database) -> None:
        self._db = db

    async def add(
        self,
        *,
        title: str,
        start_at: datetime,
        end_at: datetime | None = None,
        location: str = "",
        notes: str = "",
    ) -> CalendarEvent:
        now = _now()
        cursor = await self._db.execute(
            "INSERT INTO calendar_events (title, start_at, end_at, location, notes, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (
                title, start_at.isoformat(), end_at.isoformat() if end_at else None,
                location, notes, now,
            ),
        )
        assert cursor.lastrowid is not None
        return CalendarEvent(
            id=cursor.lastrowid, title=title, start_at=start_at, end_at=end_at,
            location=location, notes=notes, created_at=datetime.fromisoformat(now),
        )

    async def upcoming(
        self, *, since: datetime | None = None, limit: int = 20
    ) -> list[CalendarEvent]:
        pivot = (since or datetime.now(UTC)).isoformat()
        rows = await self._db.fetch_all(
            "SELECT * FROM calendar_events WHERE start_at >= ? ORDER BY start_at ASC LIMIT ?",
            (pivot, limit),
        )
        return [_to_event(r) for r in rows]

    async def between(self, start: datetime, end: datetime) -> list[CalendarEvent]:
        rows = await self._db.fetch_all(
            "SELECT * FROM calendar_events WHERE start_at >= ? AND start_at < ?"
            " ORDER BY start_at ASC",
            (start.isoformat(), end.isoformat()),
        )
        return [_to_event(r) for r in rows]

    async def delete(self, event_id: int) -> bool:
        cursor = await self._db.execute("DELETE FROM calendar_events WHERE id = ?", (event_id,))
        return cursor.rowcount > 0


class TodoRepository:
    def __init__(self, db: Database) -> None:
        self._db = db

    async def add(
        self, *, text: str, priority: Priority = "normal", due_at: datetime | None = None
    ) -> Todo:
        now = _now()
        cursor = await self._db.execute(
            "INSERT INTO todos (text, done, priority, due_at, created_at, updated_at)"
            " VALUES (?, 0, ?, ?, ?, ?)",
            (text, priority, due_at.isoformat() if due_at else None, now, now),
        )
        assert cursor.lastrowid is not None
        return Todo(
            id=cursor.lastrowid, text=text, done=False, priority=priority, due_at=due_at,
            created_at=datetime.fromisoformat(now), updated_at=datetime.fromisoformat(now),
        )

    async def list(self, *, include_done: bool = False) -> list[Todo]:
        sql = "SELECT * FROM todos"
        if not include_done:
            sql += " WHERE done = 0"
        sql += (
            " ORDER BY done ASC,"
            " CASE priority WHEN 'high' THEN 0 WHEN 'normal' THEN 1 ELSE 2 END, id ASC"
        )
        rows = await self._db.fetch_all(sql)
        return [_to_todo(r) for r in rows]

    async def set_done(self, todo_id: int, done: bool) -> bool:
        cursor = await self._db.execute(
            "UPDATE todos SET done = ?, updated_at = ? WHERE id = ?",
            (1 if done else 0, _now(), todo_id),
        )
        return cursor.rowcount > 0

    async def delete(self, todo_id: int) -> bool:
        cursor = await self._db.execute("DELETE FROM todos WHERE id = ?", (todo_id,))
        return cursor.rowcount > 0


class ScheduledRepository:
    def __init__(self, db: Database) -> None:
        self._db = db

    async def add(
        self, *, kind: ScheduleKind, label: str, due_at: datetime, recur: Recurrence = "none"
    ) -> ScheduledEvent:
        now = _now()
        cursor = await self._db.execute(
            "INSERT INTO scheduled_events (kind, label, due_at, recur, fired, created_at)"
            " VALUES (?, ?, ?, ?, 0, ?)",
            (kind, label, due_at.isoformat(), recur, now),
        )
        assert cursor.lastrowid is not None
        return ScheduledEvent(
            id=cursor.lastrowid, kind=kind, label=label, due_at=due_at, recur=recur,
            fired=False, created_at=datetime.fromisoformat(now),
        )

    async def active(self, *, kind: ScheduleKind | None = None) -> list[ScheduledEvent]:
        """Not-yet-fired events (recurring ones are always active)."""
        sql = "SELECT * FROM scheduled_events WHERE (fired = 0 OR recur != 'none')"
        params: tuple[object, ...] = ()
        if kind is not None:
            sql += " AND kind = ?"
            params = (kind,)
        sql += " ORDER BY due_at ASC"
        rows = await self._db.fetch_all(sql, params)
        return [_to_scheduled(r) for r in rows]

    async def mark_fired(self, event_id: int) -> None:
        await self._db.execute("UPDATE scheduled_events SET fired = 1 WHERE id = ?", (event_id,))

    async def reschedule(self, event_id: int, due_at: datetime) -> None:
        await self._db.execute(
            "UPDATE scheduled_events SET due_at = ?, fired = 0 WHERE id = ?",
            (due_at.isoformat(), event_id),
        )

    async def delete(self, event_id: int) -> bool:
        cursor = await self._db.execute("DELETE FROM scheduled_events WHERE id = ?", (event_id,))
        return cursor.rowcount > 0


class ClipboardRepository:
    def __init__(self, db: Database, *, max_entries: int = 200) -> None:
        self._db = db
        self._max = max_entries

    async def add(self, content: str) -> ClipEntry:
        now = _now()
        cursor = await self._db.execute(
            "INSERT INTO clipboard_history (content, created_at) VALUES (?, ?)", (content, now)
        )
        assert cursor.lastrowid is not None
        # Roll the buffer: keep only the newest max_entries.
        await self._db.execute(
            "DELETE FROM clipboard_history WHERE id NOT IN "
            "(SELECT id FROM clipboard_history ORDER BY id DESC LIMIT ?)",
            (self._max,),
        )
        return ClipEntry(
            id=cursor.lastrowid, content=content, created_at=datetime.fromisoformat(now)
        )

    async def latest(self) -> ClipEntry | None:
        row = await self._db.fetch_one("SELECT * FROM clipboard_history ORDER BY id DESC LIMIT 1")
        return _to_clip(row) if row is not None else None

    async def recent(self, *, limit: int = 20) -> list[ClipEntry]:
        rows = await self._db.fetch_all(
            "SELECT * FROM clipboard_history ORDER BY id DESC LIMIT ?", (limit,)
        )
        return [_to_clip(r) for r in rows]

    async def search(self, query: str, *, limit: int = 20) -> list[ClipEntry]:
        rows = await self._db.fetch_all(
            "SELECT * FROM clipboard_history WHERE content LIKE ? ORDER BY id DESC LIMIT ?",
            (f"%{query}%", limit),
        )
        return [_to_clip(r) for r in rows]

    async def clear(self) -> int:
        cursor = await self._db.execute("DELETE FROM clipboard_history")
        return cursor.rowcount


def _to_event(row: aiosqlite.Row) -> CalendarEvent:
    return CalendarEvent(
        id=row["id"], title=row["title"], start_at=datetime.fromisoformat(row["start_at"]),
        end_at=_dt(row["end_at"]), location=row["location"], notes=row["notes"],
        created_at=datetime.fromisoformat(row["created_at"]),
    )


def _to_todo(row: aiosqlite.Row) -> Todo:
    return Todo(
        id=row["id"], text=row["text"], done=bool(row["done"]), priority=row["priority"],
        due_at=_dt(row["due_at"]), created_at=datetime.fromisoformat(row["created_at"]),
        updated_at=datetime.fromisoformat(row["updated_at"]),
    )


def _to_scheduled(row: aiosqlite.Row) -> ScheduledEvent:
    return ScheduledEvent(
        id=row["id"], kind=row["kind"], label=row["label"],
        due_at=datetime.fromisoformat(row["due_at"]), recur=row["recur"],
        fired=bool(row["fired"]), created_at=datetime.fromisoformat(row["created_at"]),
    )


def _to_clip(row: aiosqlite.Row) -> ClipEntry:
    return ClipEntry(
        id=row["id"], content=row["content"], created_at=datetime.fromisoformat(row["created_at"])
    )
