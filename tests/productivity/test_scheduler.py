"""Scheduler: due-time firing and daily rollover."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta

from assistant.core.bus import EventBus
from assistant.database.engine import Database
from assistant.plugins.events import ScheduledFired
from assistant.productivity.scheduler import Scheduler, next_daily_occurrence
from assistant.productivity.store import ScheduledRepository


def test_next_daily_occurrence() -> None:
    base = datetime(2026, 7, 10, 9, 0, tzinfo=UTC)
    now = datetime(2026, 7, 12, 10, 0, tzinfo=UTC)
    assert next_daily_occurrence(base, now=now) == datetime(2026, 7, 13, 9, 0, tzinfo=UTC)


async def test_due_reminder_fires(db: Database, bus: EventBus) -> None:
    fired: list[ScheduledFired] = []
    done = asyncio.Event()

    async def on_fired(event: ScheduledFired) -> None:
        fired.append(event)
        done.set()

    bus.subscribe(ScheduledFired, on_fired, name="test")
    scheduler = Scheduler(bus, ScheduledRepository(db))
    # Already due -> fires promptly.
    due = datetime.now(UTC) - timedelta(seconds=1)
    await scheduler.add(kind="reminder", label="ping", due_at=due)
    await asyncio.wait_for(done.wait(), timeout=2.0)

    assert fired[0].label == "ping" and fired[0].kind == "reminder"
    # A fired one-off is no longer active.
    assert await scheduler.active(kind="reminder") == []
    await scheduler.aclose()


async def test_cancel_removes_event(db: Database, bus: EventBus) -> None:
    scheduler = Scheduler(bus, ScheduledRepository(db))
    event = await scheduler.add(
        kind="reminder", label="later", due_at=datetime.now(UTC) + timedelta(hours=1)
    )
    assert len(await scheduler.active(kind="reminder")) == 1
    assert await scheduler.cancel(event.id) is True
    assert await scheduler.active(kind="reminder") == []
    await scheduler.aclose()
