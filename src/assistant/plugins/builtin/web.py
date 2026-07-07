"""Open URLs in the default browser."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from assistant.automation import system_ops as ops
from assistant.automation.executor import get_system_executor
from assistant.plugins.api import Plugin, PluginMetadata, PluginServices
from assistant.plugins.builtin._automation_base import AutomationPlugin, require_str


class WebPlugin(AutomationPlugin):
    """Open a website in the user's default browser."""

    metadata = PluginMetadata(
        name="open_url",
        description=(
            "Open a website in the user's default browser. Provide a full "
            "http(s) URL. Use this when the user asks to open, visit, or go "
            "to a site."
        ),
        permissions=("system.web",),
        risk="safe",
    )

    parameters: Mapping[str, Any] = {
        "type": "object",
        "properties": {
            "url": {"type": "string", "description": "Full http(s) URL to open."},
        },
        "required": ["url"],
        "additionalProperties": False,
    }

    async def _dispatch(self, arguments: Mapping[str, Any]) -> str:
        url = require_str(arguments, "url")
        await self._runner.run(lambda: ops.open_url(url))
        return f"Opened {url} in the default browser."


def create_plugin(services: PluginServices) -> Plugin:
    return WebPlugin(get_system_executor())
