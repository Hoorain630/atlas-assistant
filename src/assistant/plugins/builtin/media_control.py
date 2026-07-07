"""Volume and brightness control plugin."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from assistant.automation import system_ops as ops
from assistant.automation.executor import get_system_executor
from assistant.plugins.api import Plugin, PluginMetadata, PluginServices
from assistant.plugins.builtin._automation_base import AutomationPlugin, require_int


class MediaControlPlugin(AutomationPlugin):
    """Read and set system output volume and display brightness."""

    metadata = PluginMetadata(
        name="media",
        description=(
            "Control system volume and screen brightness. Actions: "
            "'volume_get'; 'volume_set' with level 0-100; 'mute'; 'unmute'; "
            "'brightness_get'; 'brightness_set' with level 0-100."
        ),
        permissions=("system.audio", "system.display"),
        risk="safe",
    )

    parameters: Mapping[str, Any] = {
        "type": "object",
        "properties": {
            "action": {
                "type": "string",
                "enum": [
                    "volume_get",
                    "volume_set",
                    "mute",
                    "unmute",
                    "brightness_get",
                    "brightness_set",
                ],
            },
            "level": {"type": "integer", "description": "0-100 for the *_set actions."},
        },
        "required": ["action"],
        "additionalProperties": False,
    }

    async def _dispatch(self, arguments: Mapping[str, Any]) -> str:
        action = str(arguments.get("action", ""))
        if action == "volume_get":
            level = await self._runner.run(ops.get_volume)
            return f"Volume is at {level}%."
        if action == "volume_set":
            level = require_int(arguments, "level")
            await self._runner.run(lambda: ops.set_volume(level))
            return f"Volume set to {level}%."
        if action == "mute":
            await self._runner.run(lambda: ops.set_mute(True))
            return "Muted."
        if action == "unmute":
            await self._runner.run(lambda: ops.set_mute(False))
            return "Unmuted."
        if action == "brightness_get":
            level = await self._runner.run(ops.get_brightness)
            return f"Brightness is at {level}%."
        if action == "brightness_set":
            level = require_int(arguments, "level")
            await self._runner.run(lambda: ops.set_brightness(level))
            return f"Brightness set to {level}%."
        return "ERROR: unknown media action"


def create_plugin(services: PluginServices) -> Plugin:
    return MediaControlPlugin(get_system_executor())
