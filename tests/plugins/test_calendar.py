"""Calendar plugin."""

from __future__ import annotations

from assistant.database.engine import Database
from assistant.plugins.builtin.calendar import CalendarPlugin
from assistant.productivity.store import CalendarRepository


async def test_add_list_delete(db: Database) -> None:
    plugin = CalendarPlugin(CalendarRepository(db))
    added = await plugin.execute({"action": "add", "title": "Standup", "start": "2030-01-01T09:00"})
    assert "Standup" in added and "#1" in added
    listing = await plugin.execute({"action": "list"})
    assert "Standup" in listing
    deleted = await plugin.execute({"action": "delete", "id": 1})
    assert "deleted" in deleted.lower()
    assert "No upcoming events" in await plugin.execute({"action": "list"})


async def test_add_requires_start(db: Database) -> None:
    plugin = CalendarPlugin(CalendarRepository(db))
    out = await plugin.execute({"action": "add", "title": "no time"})
    assert out.startswith("ERROR:")
