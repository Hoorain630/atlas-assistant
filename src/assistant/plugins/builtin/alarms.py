"""Alarms plugin: fire at a time of day, optionally every day (persisted)."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime
from typing import Any

from assistant.plugins.api import Plugin, PluginMetadata, PluginServices
from assistant.plugins.builtin._tool_base import ToolPlugin, require_int, require_str
from assistant.productivity.models import Recurrence
from assistant.productivity.scheduler import Scheduler, get_scheduler
from assistant.productivity.timeparse import alarm_datetime, local_tzinfo


class AlarmsPlugin(ToolPlugin):
    metadata = PluginMetadata(
        name="alarms",
        description=(
            "Alarms at a time of day. action='set' with 'time' (HH:MM, 24h) and optional "
            "'label' and 'daily' (repeat every day); 'list' shows alarms; 'cancel' by id."
        ),
        permissions=(),
        risk="safe",
    )
    parameters: Mapping[str, Any] = {
        "type": "object",
        "properties": {
            "action": {"type": "string", "enum": ["set", "list", "cancel"]},
            "time": {"type": "string", "description": "HH:MM, 24-hour."},
            "label": {"type": "string"},
            "daily": {"type": "boolean"},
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
            time_str = require_str(arguments, "time")
            due = alarm_datetime(time_str, now=datetime.now(local_tzinfo()))
            label = str(arguments.get("label") or f"alarm {time_str}")
            recur: Recurrence = "daily" if arguments.get("daily") else "none"
            event = await self._scheduler.add(kind="alarm", label=label, due_at=due, recur=recur)
            suffix = " (daily)" if recur == "daily" else ""
            return f"Alarm #{event.id} '{label}' set for {due:%H:%M}{suffix}."
        if action == "list":
            events = await self._scheduler.active(kind="alarm")
            if not events:
                return "No alarms set."
            return "Alarms:\n" + "\n".join(
                f"- #{e.id} '{e.label}' at {e.due_at.astimezone():%H:%M}"
                + (" (daily)" if e.recur == "daily" else "")
                for e in events
            )
        if action == "cancel":
            ok = await self._scheduler.cancel(require_int(arguments, "id"))
            return "Alarm cancelled." if ok else "No alarm with that id."
        return "ERROR: action must be set, list, or cancel"


def create_plugin(services: PluginServices) -> Plugin:
    return AlarmsPlugin(get_scheduler(services.bus, services.db))
