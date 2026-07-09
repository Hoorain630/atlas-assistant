"""HomeData reads real productivity data for the dashboard cards."""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

from assistant.database.engine import Database
from assistant.desktop.home_data import HomeData
from assistant.productivity.store import (
    CalendarRepository,
    ScheduledRepository,
    TodoRepository,
)


@pytest.fixture
async def db(tmp_path: Path) -> AsyncIterator[Database]:
    database = Database(tmp_path / "home.db")
    await database.open()
    yield database
    await database.close()


async def test_snapshot_reads_real_rows(db: Database) -> None:
    soon = datetime.now(UTC) + timedelta(hours=2)
    await CalendarRepository(db).add(title="Standup", start_at=soon)
    await TodoRepository(db).add(text="ship the reskin", priority="high")
    await ScheduledRepository(db).add(kind="reminder", label="call mom", due_at=soon)

    plugins = SimpleNamespace(names=("a", "b", "c"))
    container = SimpleNamespace(db=db, long_term=None, plugins=plugins)
    data = HomeData(container)  # type: ignore[arg-type]
    snap = await data.snapshot()

    assert snap.events_upcoming == 1
    assert snap.next_event is not None and "Standup" in snap.next_event
    assert snap.open_todos == 1
    assert any("ship the reskin" in line for line in snap.todo_lines)
    assert any("call mom" in line for line in snap.reminder_lines)
    assert snap.plugin_count == 3
    assert snap.memory_count == 0  # no long-term store -> resolved eagerly to 0
    assert await data.memory_count() == 0


async def test_snapshot_empty_is_graceful(db: Database) -> None:
    container = SimpleNamespace(db=db, long_term=None, plugins=SimpleNamespace(names=()))
    snap = await HomeData(container).snapshot()  # type: ignore[arg-type]
    assert snap.events_upcoming == 0
    assert snap.next_event is None
    assert snap.calendar_lines == []


async def test_calendar_lines(db: Database) -> None:
    await CalendarRepository(db).add(
        title="Review", start_at=datetime.now(UTC) + timedelta(days=1)
    )
    container = SimpleNamespace(db=db, long_term=None, plugins=SimpleNamespace(names=()))
    lines = await HomeData(container).calendar_lines()  # type: ignore[arg-type]
    assert len(lines) == 1 and "Review" in lines[0]
