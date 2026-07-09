"""Spotify plugin: the 2-3 actions most useful for a voice assistant.

Actions: play (resume), pause, next (skip), and play_track (search then play).
Credentials + the OAuth refresh token are read from Phase-6 secret storage;
if they're missing the plugin returns a clear "not connected" message rather
than failing hard.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from assistant.core.config import SpotifySettings
from assistant.plugins.api import Plugin, PluginMetadata, PluginServices
from assistant.plugins.spotify.auth import SpotifyCredentials
from assistant.plugins.spotify.client import SpotifyClient
from assistant.plugins.spotify.errors import SpotifyError
from assistant.security.secrets import resolve_api_key


class SpotifyPlugin:
    metadata = PluginMetadata(
        name="spotify",
        description=(
            "Control Spotify playback on the user's active device. action='play' resumes; "
            "'pause' pauses; 'next' skips; 'play_track' searches for 'query' and plays the "
            "top match. Requires Spotify Premium and an open Spotify device."
        ),
        permissions=("network", "spotify"),
        risk="safe",
    )

    parameters: Mapping[str, Any] = {
        "type": "object",
        "properties": {
            "action": {"type": "string", "enum": ["play", "pause", "next", "play_track"]},
            "query": {"type": "string", "description": "Track/artist to search ('play_track')."},
        },
        "required": ["action"],
        "additionalProperties": False,
    }

    def __init__(self, settings: SpotifySettings) -> None:
        self._settings = settings
        self._client: SpotifyClient | None = None

    async def execute(self, arguments: Mapping[str, Any]) -> str:
        try:
            client = self._get_client()
            action = str(arguments.get("action", ""))
            if action == "play":
                await client.resume()
                return "Resumed playback."
            if action == "pause":
                await client.pause()
                return "Paused playback."
            if action == "next":
                await client.next_track()
                return "Skipped to the next track."
            if action == "play_track":
                query = arguments.get("query")
                if not isinstance(query, str) or not query.strip():
                    return "ERROR: 'query' is required for play_track"
                track = await client.search_track(query.strip())
                await client.play_uri(track.uri)
                return f"Playing {track.label()}."
            return "ERROR: action must be play, pause, next, or play_track"
        except SpotifyError as exc:
            return f"ERROR: {exc}"

    def _get_client(self) -> SpotifyClient:
        if self._client is not None:
            return self._client
        client_id = resolve_api_key(self._settings.client_id_env)
        client_secret = resolve_api_key(self._settings.client_secret_env)
        refresh_token = resolve_api_key(self._settings.refresh_token_env)
        if not (client_id and client_secret and refresh_token):
            raise SpotifyError(
                "Spotify isn't connected. Store SPOTIFY_CLIENT_ID and SPOTIFY_CLIENT_SECRET "
                "(assistant secrets set ...), then run 'assistant spotify-login'.",
                kind="not_connected",
            )
        self._client = SpotifyClient(
            SpotifyCredentials(client_id, client_secret),
            refresh_token,
            market=self._settings.market,
        )
        return self._client


def create_plugin(services: PluginServices) -> Plugin:
    return SpotifyPlugin(services.settings.integrations.spotify)
