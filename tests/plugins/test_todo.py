"""Todo plugin."""

from __future__ import annotations

from assistant.database.engine import Database
from assistant.plugins.builtin.todo import TodoPlugin
from assistant.productivity.store import TodoRepository


async def test_add_done_delete(db: Database) -> None:
    plugin = TodoPlugin(TodoRepository(db))
    assert "empty" in await plugin.execute({"action": "list"})
    added = await plugin.execute({"action": "add", "text": "buy milk", "priority": "high"})
    assert "#1" in added
    listing = await plugin.execute({"action": "list"})
    assert "buy milk" in listing and "(high)" in listing
    assert "done" in (await plugin.execute({"action": "done", "id": 1})).lower()
    assert "empty" in await plugin.execute({"action": "list"})  # done hidden
    assert "buy milk" in await plugin.execute({"action": "list", "all": True})
    assert "deleted" in (await plugin.execute({"action": "delete", "id": 1})).lower()


async def test_bad_priority(db: Database) -> None:
    plugin = TodoPlugin(TodoRepository(db))
    out = await plugin.execute({"action": "add", "text": "x", "priority": "urgent"})
    assert out.startswith("ERROR:")
