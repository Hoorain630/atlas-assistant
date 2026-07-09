"""Spotify plugin: action dispatch, not-connected path, error surfacing."""

from __future__ import annotations

import pytest

import assistant.plugins.spotify.plugin as plugin_mod
from assistant.core.config import SpotifySettings
from assistant.plugins.spotify.client import Track
from assistant.plugins.spotify.errors import SpotifyError
from assistant.plugins.spotify.plugin import SpotifyPlugin


class FakeClient:
    def __init__(self) -> None:
        self.calls: list = []

    async def resume(self) -> None:
        self.calls.append("resume")

    async def pause(self) -> None:
        self.calls.append("pause")

    async def next_track(self) -> None:
        self.calls.append("next")

    async def search_track(self, query: str) -> Track:
        self.calls.append(("search", query))
        return Track("spotify:track:1", "Song", "Artist")

    async def play_uri(self, uri: str) -> None:
        self.calls.append(("play", uri))


def _plugin_with(client: object) -> SpotifyPlugin:
    plugin = SpotifyPlugin(SpotifySettings())
    plugin._client = client  # type: ignore[assignment]
    return plugin


async def test_play_pause_next() -> None:
    client = FakeClient()
    plugin = _plugin_with(client)
    assert "Resumed" in await plugin.execute({"action": "play"})
    assert "Paused" in await plugin.execute({"action": "pause"})
    assert "Skipped" in await plugin.execute({"action": "next"})
    assert client.calls == ["resume", "pause", "next"]


async def test_play_track_searches_then_plays() -> None:
    client = FakeClient()
    out = await _plugin_with(client).execute({"action": "play_track", "query": "song"})
    assert out == "Playing Song - Artist."
    assert client.calls == [("search", "song"), ("play", "spotify:track:1")]


async def test_play_track_requires_query() -> None:
    out = await _plugin_with(FakeClient()).execute({"action": "play_track"})
    assert out.startswith("ERROR:")


async def test_not_connected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(plugin_mod, "resolve_api_key", lambda _name: None)
    plugin = SpotifyPlugin(SpotifySettings())  # no cached client -> builds from (empty) secrets
    out = await plugin.execute({"action": "play"})
    assert out.startswith("ERROR:") and "connected" in out.lower() and "not_connected" in out


async def test_spotify_error_becomes_error_string() -> None:
    class Boom:
        async def pause(self) -> None:
            raise SpotifyError("Premium required", kind="premium_required")

    out = await _plugin_with(Boom()).execute({"action": "pause"})
    assert out.startswith("ERROR:") and "premium_required" in out


async def test_unknown_action() -> None:
    out = await _plugin_with(FakeClient()).execute({"action": "shuffle"})
    assert out.startswith("ERROR:")
