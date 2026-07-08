"""YouTube search plugin (keyless yt-dlp flat extraction)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from assistant.plugins.api import Plugin, PluginMetadata, PluginServices
from assistant.plugins.builtin._web_base import WebPlugin, require_str
from assistant.web.youtube import youtube_search


class YouTubePlugin(WebPlugin):
    metadata = PluginMetadata(
        name="youtube",
        description="Search YouTube for videos. Provide 'query'. Returns titles, channels, URLs.",
        permissions=("network",),
        risk="safe",
    )
    parameters: Mapping[str, Any] = {
        "type": "object",
        "properties": {"query": {"type": "string"}, "max_results": {"type": "integer"}},
        "required": ["query"],
        "additionalProperties": False,
    }

    def __init__(self, *, max_results: int) -> None:
        self._max = max_results

    async def _run(self, arguments: Mapping[str, Any]) -> str:
        query = require_str(arguments, "query")
        count = int(arguments.get("max_results") or self._max)
        videos = await youtube_search(query, max_results=count)
        if not videos:
            return f"No YouTube results for {query!r}."
        lines = [
            f"- {v.title} [{v.channel}{', ' + v.duration if v.duration else ''}]\n  {v.url}"
            for v in videos
        ]
        return f"{len(videos)} videos for {query!r}:\n" + "\n".join(lines)


def create_plugin(services: PluginServices) -> Plugin:
    return YouTubePlugin(max_results=services.settings.web.youtube_max_results)
