"""Desktop notification plugin."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from assistant.automation import system_ops as ops
from assistant.automation.executor import get_system_executor
from assistant.plugins.api import Plugin, PluginMetadata, PluginServices
from assistant.plugins.builtin._automation_base import AutomationPlugin, require_str


class NotifyPlugin(AutomationPlugin):
    """Show a Windows desktop toast notification."""

    metadata = PluginMetadata(
        name="notify",
        description=(
            "Show a desktop notification (Windows toast) with a title and "
            "message. Use this to get the user's attention when a "
            "background task finishes or something needs them - not for "
            "normal conversational replies."
        ),
        permissions=("system.notify",),
        risk="safe",
    )

    parameters: Mapping[str, Any] = {
        "type": "object",
        "properties": {
            "title": {"type": "string", "description": "Notification title."},
            "message": {"type": "string", "description": "Notification body."},
        },
        "required": ["title", "message"],
        "additionalProperties": False,
    }

    async def _dispatch(self, arguments: Mapping[str, Any]) -> str:
        title = require_str(arguments, "title")
        message = require_str(arguments, "message")
        await self._runner.run(lambda: ops.show_notification(title, message))
        return f"Showed notification '{title}'."


def create_plugin(services: PluginServices) -> Plugin:
    return NotifyPlugin(get_system_executor())
