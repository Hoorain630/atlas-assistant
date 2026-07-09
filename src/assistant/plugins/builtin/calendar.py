"""Local-first calendar plugin (persisted in SQLite).

Google Calendar hook: a future ``google_calendar`` plugin would sync against
the same :class:`CalendarRepository` - pushing local events to the Google API
and pulling remote events back into these rows - so nothing else in the app
needs to know the calendar's source. That integration is intentionally not
built here.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from assistant.plugins.api import Plugin, PluginMetadata, PluginServices
from assistant.plugins.builtin._tool_base import ToolPlugin, require_str
from assistant.productivity.store import CalendarRepository
from assistant.productivity.timeparse import parse_datetime


class CalendarPlugin(ToolPlugin):
    metadata = PluginMetadata(
        name="calendar",
        description=(
            "Local calendar. action='add' (title, start as ISO datetime, optional end, "
            "location, notes); 'list' shows upcoming events; 'delete' by id."
        ),
        permissions=(),
        risk="safe",
    )
    parameters: Mapping[str, Any] = {
        "type": "object",
        "properties": {
            "action": {"type": "string", "enum": ["add", "list", "delete"]},
            "title": {"type": "string"},
            "start": {"type": "string", "description": "ISO datetime, e.g. 2026-07-10T15:00."},
            "end": {"type": "string"},
            "location": {"type": "string"},
            "notes": {"type": "string"},
            "id": {"type": "integer"},
        },
        "required": ["action"],
        "additionalProperties": False,
    }

    def __init__(self, repo: CalendarRepository) -> None:
        self._repo = repo

    async def _run(self, arguments: Mapping[str, Any]) -> str:
        action = str(arguments.get("action", ""))
        if action == "add":
            event = await self._repo.add(
                title=require_str(arguments, "title"),
                start_at=parse_datetime(require_str(arguments, "start")),
                end_at=parse_datetime(str(arguments["end"])) if arguments.get("end") else None,
                location=str(arguments.get("location", "")),
                notes=str(arguments.get("notes", "")),
            )
            return f"Added event #{event.id}: {event.title} at {event.start_at:%Y-%m-%d %H:%M}"
        if action == "list":
            events = await self._repo.upcoming()
            if not events:
                return "No upcoming events."
            return "Upcoming events:\n" + "\n".join(
                f"- #{e.id} {e.start_at:%Y-%m-%d %H:%M} {e.title}"
                + (f" @ {e.location}" if e.location else "")
                for e in events
            )
        if action == "delete":
            ok = await self._repo.delete(int(arguments.get("id", 0)))
            return "Event deleted." if ok else "No event with that id."
        return "ERROR: action must be add, list, or delete"


def create_plugin(services: PluginServices) -> Plugin:
    return CalendarPlugin(CalendarRepository(services.db))
