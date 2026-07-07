"""Notes plugin: persistent CRUD over the SQLite ``notes`` table."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from assistant.database.repositories import NotesRepository
from assistant.models.note import Note
from assistant.plugins.api import Plugin, PluginMetadata, PluginServices

_MAX_TEXT_CHARS = 4000


class NotesPlugin:
    """Add, list, get, update, delete, and search the user's notes."""

    metadata = PluginMetadata(
        name="notes",
        description=(
            "Manage the user's persistent notes. Call when the user asks to "
            "write something down, look up their notes, or change/remove "
            "one. Actions: add(text), list, get(id), update(id, text), "
            "delete(id), search(query). Notes survive restarts."
        ),
        permissions=("database",),
        risk="safe",
    )

    parameters: Mapping[str, Any] = {
        "type": "object",
        "properties": {
            "action": {
                "type": "string",
                "enum": ["add", "list", "get", "update", "delete", "search"],
                "description": "What to do.",
            },
            "text": {
                "type": "string",
                "description": "Note content (actions 'add' and 'update').",
            },
            "id": {
                "type": "integer",
                "description": "Note id (actions 'get', 'update', 'delete').",
            },
            "query": {
                "type": "string",
                "description": "Substring to search for (action 'search').",
            },
        },
        "required": ["action"],
        "additionalProperties": False,
    }

    def __init__(self, notes: NotesRepository) -> None:
        self._notes = notes

    async def execute(self, arguments: Mapping[str, Any]) -> str:
        action = str(arguments.get("action", ""))
        if action == "add":
            return await self._add(arguments)
        if action == "list":
            return await self._list()
        if action == "get":
            return await self._get(arguments)
        if action == "update":
            return await self._update(arguments)
        if action == "delete":
            return await self._delete(arguments)
        if action == "search":
            return await self._search(arguments)
        return "ERROR: action must be one of: add, list, get, update, delete, search"

    async def _add(self, arguments: Mapping[str, Any]) -> str:
        text = str(arguments.get("text", "")).strip()
        if not text:
            return "ERROR: 'text' is required for action='add'"
        if len(text) > _MAX_TEXT_CHARS:
            return f"ERROR: note text exceeds {_MAX_TEXT_CHARS} characters"
        note = await self._notes.add(text)
        return f"Saved note #{note.id}."

    async def _list(self) -> str:
        notes = await self._notes.list_recent()
        if not notes:
            return "No notes yet."
        return "Notes:\n" + "\n".join(_format(note) for note in notes)

    async def _get(self, arguments: Mapping[str, Any]) -> str:
        note_id = _parse_id(arguments)
        if note_id is None:
            return "ERROR: a numeric 'id' is required for action='get'"
        note = await self._notes.get(note_id)
        if note is None:
            return f"ERROR: note #{note_id} not found"
        return _format(note)

    async def _update(self, arguments: Mapping[str, Any]) -> str:
        note_id = _parse_id(arguments)
        text = str(arguments.get("text", "")).strip()
        if note_id is None or not text:
            return "ERROR: 'id' and 'text' are required for action='update'"
        if len(text) > _MAX_TEXT_CHARS:
            return f"ERROR: note text exceeds {_MAX_TEXT_CHARS} characters"
        if not await self._notes.update(note_id, text):
            return f"ERROR: note #{note_id} not found"
        return f"Updated note #{note_id}."

    async def _delete(self, arguments: Mapping[str, Any]) -> str:
        note_id = _parse_id(arguments)
        if note_id is None:
            return "ERROR: a numeric 'id' is required for action='delete'"
        if not await self._notes.delete(note_id):
            return f"ERROR: note #{note_id} not found"
        return f"Deleted note #{note_id}."

    async def _search(self, arguments: Mapping[str, Any]) -> str:
        query = str(arguments.get("query", "")).strip()
        if not query:
            return "ERROR: 'query' is required for action='search'"
        notes = await self._notes.search(query)
        if not notes:
            return f"No notes matching '{query}'."
        return f"Notes matching '{query}':\n" + "\n".join(_format(note) for note in notes)


def _parse_id(arguments: Mapping[str, Any]) -> int | None:
    raw = arguments.get("id")
    try:
        return int(raw)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None


def _format(note: Note) -> str:
    return f"#{note.id} [{note.updated_at:%Y-%m-%d}] {note.text}"


def create_plugin(services: PluginServices) -> Plugin:
    return NotesPlugin(NotesRepository(services.db))
