"""Web search and current-news plugin (keyless DuckDuckGo)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from assistant.plugins.api import Plugin, PluginMetadata, PluginServices
from assistant.plugins.builtin._web_base import WebPlugin, require_str
from assistant.web.search import DdgsSearch, SearchProvider, SearchResult


class WebSearchPlugin(WebPlugin):
    metadata = PluginMetadata(
        name="web_search",
        description=(
            "Search the web or current news. action='search' for general web results, "
            "action='news' for recent news. Provide 'query'. Returns titles, URLs, and "
            "snippets."
        ),
        permissions=("network",),
        risk="safe",
    )

    parameters: Mapping[str, Any] = {
        "type": "object",
        "properties": {
            "action": {"type": "string", "enum": ["search", "news"]},
            "query": {"type": "string"},
            "max_results": {"type": "integer"},
        },
        "required": ["query"],
        "additionalProperties": False,
    }

    def __init__(self, search: SearchProvider, *, max_results: int) -> None:
        self._search = search
        self._max = max_results

    async def _run(self, arguments: Mapping[str, Any]) -> str:
        query = require_str(arguments, "query")
        count = int(arguments.get("max_results") or self._max)
        action = str(arguments.get("action") or "search")
        if action == "news":
            results = await self._search.news(query, max_results=count)
            label = "news"
        else:
            results = await self._search.search(query, max_results=count)
            label = "results"
        if not results:
            return f"No {label} for {query!r}."
        return f"{len(results)} {label} for {query!r}:\n" + "\n".join(_format(r) for r in results)


def _format(result: SearchResult) -> str:
    snippet = result.snippet[:200]
    extra = f" ({result.source})" if result.source else ""
    return f"- {result.title}{extra}\n  {result.url}\n  {snippet}"


def create_plugin(services: PluginServices) -> Plugin:
    return WebSearchPlugin(DdgsSearch(), max_results=services.settings.web.search_max_results)
