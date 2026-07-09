"""Reminders plugin."""

from __future__ import annotations

from assistant.core.bus import EventBus
from assistant.database.engine import Database
from assistant.plugins.builtin.reminders import RemindersPlugin
from assistant.productivity.scheduler import Scheduler
from assistant.productivity.store import ScheduledRepository


async def test_set_list_cancel(db: Database, bus: EventBus) -> None:
    scheduler = Scheduler(bus, ScheduledRepository(db))
    plugin = RemindersPlugin(scheduler)
    assert "No reminders" in await plugin.execute({"action": "list"})
    out = await plugin.execute({"action": "set", "label": "call mom", "in_minutes": 60})
    assert "call mom" in out and "#1" in out
    assert "call mom" in await plugin.execute({"action": "list"})
    assert "cancelled" in (await plugin.execute({"action": "cancel", "id": 1})).lower()
    assert "No reminders" in await plugin.execute({"action": "list"})
    await scheduler.aclose()


async def test_set_requires_time(db: Database, bus: EventBus) -> None:
    scheduler = Scheduler(bus, ScheduledRepository(db))
    plugin = RemindersPlugin(scheduler)
    out = await plugin.execute({"action": "set", "label": "x"})
    assert out.startswith("ERROR:")
    await scheduler.aclose()
