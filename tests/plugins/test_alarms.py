"""Alarms plugin."""

from __future__ import annotations

from assistant.core.bus import EventBus
from assistant.database.engine import Database
from assistant.plugins.builtin.alarms import AlarmsPlugin
from assistant.productivity.scheduler import Scheduler
from assistant.productivity.store import ScheduledRepository


async def test_set_daily_list_cancel(db: Database, bus: EventBus) -> None:
    scheduler = Scheduler(bus, ScheduledRepository(db))
    plugin = AlarmsPlugin(scheduler)
    out = await plugin.execute({"action": "set", "time": "07:30", "label": "wake", "daily": True})
    assert "wake" in out and "daily" in out
    listing = await plugin.execute({"action": "list"})
    assert "wake" in listing and "07:30" in listing and "(daily)" in listing
    assert "cancelled" in (await plugin.execute({"action": "cancel", "id": 1})).lower()
    await scheduler.aclose()


async def test_bad_time(db: Database, bus: EventBus) -> None:
    scheduler = Scheduler(bus, ScheduledRepository(db))
    plugin = AlarmsPlugin(scheduler)
    out = await plugin.execute({"action": "set", "time": "99:99"})
    assert out.startswith("ERROR:")
    await scheduler.aclose()
