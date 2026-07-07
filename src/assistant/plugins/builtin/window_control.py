"""Window management plugin: list, focus, minimize, maximize, restore."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from assistant.automation import system_ops as ops
from assistant.automation.executor import get_system_executor
from assistant.plugins.api import Plugin, PluginMetadata, PluginServices
from assistant.plugins.builtin._automation_base import AutomationPlugin, require_str

_STATE_ACTIONS = {"minimize", "maximize", "restore"}


class WindowControlPlugin(AutomationPlugin):
    """Enumerate and manipulate open windows."""

    metadata = PluginMetadata(
        name="windows",
        description=(
            "Manage open windows. action='list' returns the titles of all "
            "visible windows; 'focus', 'minimize', 'maximize', and "
            "'restore' act on the first window whose title contains "
            "'title' (case-insensitive). Use this to switch to or resize an "
            "app that is already running."
        ),
        permissions=("system.windows",),
        risk="safe",
    )

    parameters: Mapping[str, Any] = {
        "type": "object",
        "properties": {
            "action": {
                "type": "string",
                "enum": ["list", "focus", "minimize", "maximize", "restore"],
            },
            "title": {
                "type": "string",
                "description": "Substring of the target window title (not needed for 'list').",
            },
        },
        "required": ["action"],
        "additionalProperties": False,
    }

    async def _dispatch(self, arguments: Mapping[str, Any]) -> str:
        action = str(arguments.get("action", ""))
        if action == "list":
            titles = await self._runner.run(ops.list_windows)
            if not titles:
                return "No visible windows."
            return "Open windows:\n" + "\n".join(f"- {title}" for title in titles)
        if action == "focus":
            title = require_str(arguments, "title")
            matched = await self._runner.run(lambda: ops.focus_window(title))
            return f"Focused '{matched}'."
        if action in _STATE_ACTIONS:
            title = require_str(arguments, "title")
            matched = await self._runner.run(lambda: ops.set_window_state(title, action))
            return f"{action.capitalize()}d '{matched}'."
        return "ERROR: action must be one of: list, focus, minimize, maximize, restore"


def create_plugin(services: PluginServices) -> Plugin:
    return WindowControlPlugin(get_system_executor())
