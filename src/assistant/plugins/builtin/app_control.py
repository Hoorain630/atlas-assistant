"""Application control plugin: open and close apps (including games)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from assistant.automation import system_ops as ops
from assistant.automation.executor import get_system_executor
from assistant.plugins.api import Plugin, PluginMetadata, PluginServices
from assistant.plugins.builtin._automation_base import AutomationPlugin, require_str


class AppControlPlugin(AutomationPlugin):
    """Launch applications and close their windows."""

    metadata = PluginMetadata(
        name="app_control",
        description=(
            "Open or close desktop applications and games. Call with "
            "action='open' and name (an app name like 'notepad', an "
            "executable path, or a game) to launch it; action='close' and "
            "name to gracefully close matching windows. Use the 'windows' "
            "tool to focus or resize already-open windows."
        ),
        permissions=("system.apps",),
        risk="safe",
    )

    parameters: Mapping[str, Any] = {
        "type": "object",
        "properties": {
            "action": {"type": "string", "enum": ["open", "close"]},
            "name": {"type": "string", "description": "App name, path, or window title."},
        },
        "required": ["action", "name"],
        "additionalProperties": False,
    }

    async def _dispatch(self, arguments: Mapping[str, Any]) -> str:
        action = arguments.get("action")
        name = require_str(arguments, "name")
        if action == "open":
            return await self._runner.run(lambda: ops.launch_app(name))
        if action == "close":
            count = await self._runner.run(lambda: ops.close_app(name))
            return f"Closed {count} window(s) matching '{name}'."
        return "ERROR: action must be 'open' or 'close'"


def create_plugin(services: PluginServices) -> Plugin:
    return AppControlPlugin(get_system_executor())
