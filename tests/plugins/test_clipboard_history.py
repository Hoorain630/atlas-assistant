"""Clipboard history plugin."""

from __future__ import annotations

from assistant.database.engine import Database
from assistant.plugins.builtin.clipboard_history import ClipboardHistoryPlugin
from assistant.productivity.store import ClipboardRepository


async def test_capture_add_search_clear(db: Database) -> None:
    plugin = ClipboardHistoryPlugin(ClipboardRepository(db), reader=lambda: "copied text")
    assert "#" in await plugin.execute({"action": "capture"})
    await plugin.execute({"action": "add", "text": "another entry"})
    listing = await plugin.execute({"action": "list"})
    assert "another entry" in listing and "copied text" in listing
    found = await plugin.execute({"action": "search", "query": "another"})
    assert "another entry" in found
    assert "No matching" in await plugin.execute({"action": "search", "query": "zzz"})
    assert "Cleared 2" in await plugin.execute({"action": "clear"})


async def test_capture_empty_clipboard(db: Database) -> None:
    plugin = ClipboardHistoryPlugin(ClipboardRepository(db), reader=lambda: "   ")
    assert "empty" in (await plugin.execute({"action": "capture"})).lower()


async def test_watch_toggle(db: Database) -> None:
    plugin = ClipboardHistoryPlugin(ClipboardRepository(db), reader=lambda: "x")
    assert "on" in (await plugin.execute({"action": "watch", "on": True})).lower()
    assert "off" in (await plugin.execute({"action": "watch", "on": False})).lower()
    await plugin.aclose()
