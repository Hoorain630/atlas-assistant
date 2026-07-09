"""Reminders plugin: fire once at a datetime or after a delay (persisted)."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from typing import Any

from assistant.plugins.api import Plugin, PluginMetadata, PluginServices
from assistant.plugins.builtin._tool_base import ToolPlugin, require_int, require_str
from assistant.productivity.scheduler import Scheduler, get_scheduler
from assistant.productivity.timeparse import parse_datetime


class RemindersPlugin(ToolPlugin):
    metadata = PluginMetadata(
        name="reminders",
        description=(
            "One-off reminders. action='set' with 'label' and either 'at' (ISO datetime) "
            "or 'in_minutes'; 'list' shows pending reminders; 'cancel' by id. The user is "
            "notified when a reminder fires."
        ),
        permissions=(),
        risk="safe",
    )
    parameters: Mapping[str, Any] = {
        "type": "object",
        "properties": {
            "action": {"type": "string", "enum": ["set", "list", "cancel"]},
            "label": {"type": "string"},
            "at": {"type": "string", "description": "ISO datetime to fire at."},
            "in_minutes": {"type": "number", "description": "Fire this many minutes from now."},
            "id": {"type": "integer"},
        },
        "required": ["action"],
        "additionalProperties": False,
    }

    def __init__(self, scheduler: Scheduler) -> None:
        self._scheduler = scheduler

    async def _run(self, arguments: Mapping[str, Any]) -> str:
        action = str(arguments.get("action", ""))
        if action == "set":
            label = require_str(arguments, "label")
            due = self._due(arguments)
            event = await self._scheduler.add(kind="reminder", label=label, due_at=due)
            return f"Reminder #{event.id} '{label}' set for {due.astimezone():%Y-%m-%d %H:%M}."
        if action == "list":
            events = await self._scheduler.active(kind="reminder")
            if not events:
                return "No reminders pending."
            return "Reminders:\n" + "\n".join(
                f"- #{e.id} '{e.label}' at {e.due_at.astimezone():%Y-%m-%d %H:%M}" for e in events
            )
        if action == "cancel":
            ok = await self._scheduler.cancel(require_int(arguments, "id"))
            return "Reminder cancelled." if ok else "No reminder with that id."
        return "ERROR: action must be set, list, or cancel"

    def _due(self, arguments: Mapping[str, Any]) -> datetime:
        if arguments.get("in_minutes") is not None:
            minutes = float(arguments["in_minutes"])
            if minutes <= 0:
                raise ValueError("in_minutes must be positive")
            return datetime.now(UTC) + timedelta(minutes=minutes)
        if arguments.get("at"):
            return parse_datetime(str(arguments["at"]))
        raise ValueError("provide either 'at' or 'in_minutes'")


def create_plugin(services: PluginServices) -> Plugin:
    return RemindersPlugin(get_scheduler(services.bus, services.db))
