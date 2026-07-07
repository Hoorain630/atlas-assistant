"""Clipboard read/write plugin."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from assistant.automation import system_ops as ops
from assistant.automation.executor import get_system_executor
from assistant.plugins.api import Plugin, PluginMetadata, PluginServices
from assistant.plugins.builtin._automation_base import AutomationPlugin, require_str

_PREVIEW = 200


class ClipboardPlugin(AutomationPlugin):
    """Read from and write to the system clipboard."""

    metadata = PluginMetadata(
        name="clipboard",
        description=(
            "Read or write the system clipboard. action='get' returns the "
            "current clipboard text; action='set' with 'text' replaces it. "
            "Use 'get' to see what the user just copied."
        ),
        permissions=("system.clipboard",),
        risk="safe",
    )

    parameters: Mapping[str, Any] = {
        "type": "object",
        "properties": {
            "action": {"type": "string", "enum": ["get", "set"]},
            "text": {"type": "string", "description": "Text to place on the clipboard ('set')."},
        },
        "required": ["action"],
        "additionalProperties": False,
    }

    async def _dispatch(self, arguments: Mapping[str, Any]) -> str:
        action = str(arguments.get("action", ""))
        if action == "get":
            text = await self._runner.run(ops.get_clipboard)
            if not text:
                return "The clipboard is empty."
            preview = text[:_PREVIEW] + ("..." if len(text) > _PREVIEW else "")
            return f"Clipboard ({len(text)} chars): {preview}"
        if action == "set":
            text = require_str(arguments, "text")
            await self._runner.run(lambda: ops.set_clipboard(text))
            return f"Copied {len(text)} characters to the clipboard."
        return "ERROR: action must be 'get' or 'set'"


def create_plugin(services: PluginServices) -> Plugin:
    return ClipboardPlugin(get_system_executor())
