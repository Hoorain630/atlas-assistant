"""Productivity repositories against a temporary database."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from assistant.database.engine import Database
from assistant.productivity.store import (
    CalendarRepository,
    ClipboardRepository,
    ScheduledRepository,
    TodoRepository,
)


async def test_calendar_upcoming_and_delete(db: Database) -> None:
    repo = CalendarRepository(db)
    now = datetime.now(UTC)
    past = await repo.add(title="old", start_at=now - timedelta(days=1))
    soon = await repo.add(title="soon", start_at=now + timedelta(hours=1))
    upcoming = await repo.upcoming()
    assert [e.id for e in upcoming] == [soon.id]  # past excluded
    assert await repo.delete(past.id) is True


async def test_todo_priority_ordering_and_done(db: Database) -> None:
    repo = TodoRepository(db)
    await repo.add(text="low task", priority="low")
    high = await repo.add(text="high task", priority="high")
    todos = await repo.list()
    assert todos[0].id == high.id  # high sorts first
    await repo.set_done(high.id, True)
    assert [t.id for t in await repo.list()] != [high.id]  # done hidden by default
    assert any(t.done for t in await repo.list(include_done=True))


async def test_clipboard_rolling_buffer(db: Database) -> None:
    repo = ClipboardRepository(db, max_entries=3)
    for i in range(5):
        await repo.add(f"entry {i}")
    recent = await repo.recent()
    assert len(recent) == 3  # capped
    assert recent[0].content == "entry 4"  # newest first
    assert [e.content for e in await repo.search("entry 3")] == ["entry 3"]
    assert await repo.clear() == 3


async def test_scheduled_active_excludes_fired_one_offs(db: Database) -> None:
    repo = ScheduledRepository(db)
    now = datetime.now(UTC)
    once = await repo.add(kind="reminder", label="once", due_at=now)
    daily = await repo.add(kind="alarm", label="wake", due_at=now, recur="daily")
    await repo.mark_fired(once.id)
    await repo.mark_fired(daily.id)
    active = {e.label for e in await repo.active()}
    assert active == {"wake"}  # fired one-off gone; recurring stays
    assert {e.label for e in await repo.active(kind="alarm")} == {"wake"}
