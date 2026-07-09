"""Clipboard history: a searchable rolling buffer, persisted in SQLite.

Records clipboard entries (on demand via 'capture', or continuously when the
background watcher is turned on) and keeps the newest N. Auto-capture is
opt-in (action='watch', on=true) rather than always-on, since a background
clipboard reader is privacy-sensitive.
"""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import Callable, Mapping
from typing import Any

from loguru import logger

from assistant.plugins.api import Plugin, PluginMetadata, PluginServices
from assistant.plugins.builtin._tool_base import ToolPlugin, require_str
from assistant.productivity.store import ClipboardRepository

_POLL_SECONDS = 1.5


def _read_clipboard() -> str:
    import pyperclip

    return str(pyperclip.paste())


class ClipboardHistoryPlugin(ToolPlugin):
    metadata = PluginMetadata(
        name="clipboard_history",
        description=(
            "Searchable clipboard history. action='capture' records the current clipboard; "
            "'add' (text) records text; 'list' shows recent entries; 'search' (query) finds "
            "matches; 'clear' empties it; 'watch' (on=true/false) toggles auto-capture."
        ),
        permissions=("system.clipboard",),
        risk="safe",
    )
    parameters: Mapping[str, Any] = {
        "type": "object",
        "properties": {
            "action": {
                "type": "string",
                "enum": ["capture", "add", "list", "search", "clear", "watch"],
            },
            "text": {"type": "string"},
            "query": {"type": "string"},
            "on": {"type": "boolean"},
        },
        "required": ["action"],
        "additionalProperties": False,
    }

    def __init__(
        self, repo: ClipboardRepository, *, reader: Callable[[], str] = _read_clipboard
    ) -> None:
        self._repo = repo
        self._reader = reader
        self._watch_task: asyncio.Task[None] | None = None
        self._last_seen: str | None = None

    async def _run(self, arguments: Mapping[str, Any]) -> str:
        action = str(arguments.get("action", ""))
        if action == "capture":
            content = await self._read()
            if not content.strip():
                return "Clipboard is empty."
            entry = await self._repo.add(content)
            return f"Captured clipboard entry #{entry.id}."
        if action == "add":
            entry = await self._repo.add(require_str(arguments, "text"))
            return f"Saved entry #{entry.id}."
        if action == "list":
            entries = await self._repo.recent()
            if not entries:
                return "Clipboard history is empty."
            return "Recent clipboard entries:\n" + "\n".join(
                f"- #{e.id} {_preview(e.content)}" for e in entries
            )
        if action == "search":
            entries = await self._repo.search(require_str(arguments, "query"))
            if not entries:
                return "No matching clipboard entries."
            return "Matches:\n" + "\n".join(f"- #{e.id} {_preview(e.content)}" for e in entries)
        if action == "clear":
            count = await self._repo.clear()
            return f"Cleared {count} clipboard entries."
        if action == "watch":
            return self._set_watch(bool(arguments.get("on", True)))
        return "ERROR: unknown action"

    async def _read(self) -> str:
        try:
            return await asyncio.to_thread(self._reader)
        except Exception as exc:
            raise ValueError(f"could not read the clipboard: {exc}") from exc

    def _set_watch(self, on: bool) -> str:
        if on and (self._watch_task is None or self._watch_task.done()):
            self._watch_task = asyncio.ensure_future(self._watch_loop())
            return "Clipboard auto-capture is on."
        if not on and self._watch_task is not None:
            self._watch_task.cancel()
            self._watch_task = None
            return "Clipboard auto-capture is off."
        return "Clipboard auto-capture is already " + ("on." if on else "off.")

    async def _watch_loop(self) -> None:
        try:
            while True:
                await asyncio.sleep(_POLL_SECONDS)
                with contextlib.suppress(Exception):
                    content = await asyncio.to_thread(self._reader)
                    if content and content != self._last_seen:
                        self._last_seen = content
                        await self._repo.add(content)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.opt(exception=True).warning("Clipboard watcher stopped")

    async def aclose(self) -> None:
        if self._watch_task is not None:
            self._watch_task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await self._watch_task
            self._watch_task = None


def _preview(content: str) -> str:
    single_line = " ".join(content.split())
    return single_line[:80] + ("..." if len(single_line) > 80 else "")


def create_plugin(services: PluginServices) -> Plugin:
    return ClipboardHistoryPlugin(ClipboardRepository(services.db))
