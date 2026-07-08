"""Keyless YouTube search via yt-dlp (flat extraction, no download)."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Any

from assistant.web.errors import WebError


@dataclass(frozen=True)
class Video:
    title: str
    url: str
    channel: str
    duration: str


async def youtube_search(query: str, *, max_results: int = 5) -> list[Video]:
    return await asyncio.to_thread(_search_sync, query, max_results)


def _search_sync(query: str, max_results: int) -> list[Video]:
    try:
        import yt_dlp
    except ImportError as exc:
        raise WebError(
            "YouTube search needs yt-dlp (the 'web' extra)", kind="backend_missing"
        ) from exc
    options = {"quiet": True, "no_warnings": True, "extract_flat": True, "skip_download": True}
    try:
        with yt_dlp.YoutubeDL(options) as ydl:
            info = ydl.extract_info(f"ytsearch{max_results}:{query}", download=False)
    except Exception as exc:
        raise WebError(f"YouTube search failed: {exc}", kind="backend_error") from exc
    entries = (info or {}).get("entries") or []
    return [_video(entry) for entry in entries if entry]


def _video(entry: dict[str, Any]) -> Video:
    url = entry.get("url") or ""
    if not url.startswith("http"):
        url = f"https://www.youtube.com/watch?v={entry.get('id', '')}"
    return Video(
        title=str(entry.get("title", "")),
        url=url,
        channel=str(entry.get("channel") or entry.get("uploader") or ""),
        duration=_format_duration(entry.get("duration")),
    )


def _format_duration(seconds: Any) -> str:
    if not isinstance(seconds, (int, float)) or seconds <= 0:
        return ""
    total = int(seconds)
    return f"{total // 60}:{total % 60:02d}"
