"""Wikipedia lookup plugin (keyless REST/action API)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from assistant.plugins.api import Plugin, PluginMetadata, PluginServices
from assistant.plugins.builtin._web_base import WebPlugin, require_str
from assistant.web.reference import wikipedia_lookup


class WikipediaPlugin(WebPlugin):
    metadata = PluginMetadata(
        name="wikipedia",
        description="Look up a topic on Wikipedia and return a summary. Provide 'query'.",
        permissions=("network",),
        risk="safe",
    )
    parameters: Mapping[str, Any] = {
        "type": "object",
        "properties": {"query": {"type": "string"}},
        "required": ["query"],
        "additionalProperties": False,
    }

    async def _run(self, arguments: Mapping[str, Any]) -> str:
        summary = await wikipedia_lookup(require_str(arguments, "query"))
        return f"{summary.title}\n\n{summary.extract}\n\n{summary.url}"


def create_plugin(services: PluginServices) -> Plugin:
    return WikipediaPlugin()
