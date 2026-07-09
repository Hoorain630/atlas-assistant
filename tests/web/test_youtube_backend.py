"""youtube_search parsing (yt-dlp faked) + pure formatting helpers."""

from __future__ import annotations

import sys
import types

import pytest

from assistant.web.errors import WebError
from assistant.web.youtube import _format_duration, _video, youtube_search


def _fake_ytdlp(entries: list | None = None, error: Exception | None = None) -> types.ModuleType:
    module = types.ModuleType("yt_dlp")

    class YoutubeDL:
        def __init__(self, opts: dict) -> None:
            self.opts = opts

        def __enter__(self) -> YoutubeDL:
            return self

        def __exit__(self, *_exc: object) -> bool:
            return False

        def extract_info(self, query: str, download: bool = False) -> dict:
            if error:
                raise error
            return {"entries": entries or []}

    module.YoutubeDL = YoutubeDL  # type: ignore[attr-defined]
    return module


async def test_search_builds_watch_urls(monkeypatch: pytest.MonkeyPatch) -> None:
    entries = [{"title": "Cool", "id": "abc123", "channel": "Chan", "duration": 75}]
    monkeypatch.setitem(sys.modules, "yt_dlp", _fake_ytdlp(entries))
    videos = await youtube_search("lofi", max_results=1)
    assert videos[0].title == "Cool"
    assert videos[0].url == "https://www.youtube.com/watch?v=abc123"
    assert videos[0].duration == "1:15"


async def test_search_backend_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "yt_dlp", _fake_ytdlp(error=RuntimeError("no net")))
    with pytest.raises(WebError) as exc:
        await youtube_search("q")
    assert exc.value.kind == "backend_error"


def test_video_keeps_full_url() -> None:
    video = _video({"title": "T", "url": "https://youtu.be/xyz", "uploader": "U"})
    assert video.url == "https://youtu.be/xyz"
    assert video.channel == "U"


def test_format_duration() -> None:
    assert _format_duration(75) == "1:15"
    assert _format_duration(0) == ""
    assert _format_duration(None) == ""
    assert _format_duration(605) == "10:05"
