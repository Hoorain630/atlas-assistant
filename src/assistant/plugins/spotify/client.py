"""Spotify Web API client: search + playback control.

Holds credentials + a refresh token, transparently refreshes the short-lived
access token, and maps the API's status codes to a small
:class:`SpotifyError` taxonomy (Premium required, no active device, etc.).
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from assistant.plugins.spotify.auth import SpotifyCredentials, refresh_access_token
from assistant.plugins.spotify.errors import SpotifyError

_API = "https://api.spotify.com/v1"


@dataclass(frozen=True)
class Track:
    uri: str
    name: str
    artist: str

    def label(self) -> str:
        return f"{self.name} - {self.artist}" if self.artist else self.name


class SpotifyClient:
    def __init__(
        self,
        credentials: SpotifyCredentials,
        refresh_token: str,
        *,
        market: str = "US",
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._creds = credentials
        self._refresh_token = refresh_token
        self._market = market
        self._clock = clock
        self._access_token: str | None = None
        self._expires_at = 0.0

    async def _token(self) -> str:
        if self._access_token is not None and self._clock() < self._expires_at:
            return self._access_token
        token = await refresh_access_token(self._creds, self._refresh_token)
        self._access_token = token.access_token
        self._expires_at = self._clock() + token.expires_in - 30
        return self._access_token

    async def _request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        json: dict[str, Any] | None = None,
        retry: bool = True,
    ) -> dict[str, Any]:
        httpx = _httpx()
        token = await self._token()
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                response = await client.request(
                    method, f"{_API}{path}", params=params, json=json,
                    headers={"Authorization": f"Bearer {token}"},
                )
        except httpx.HTTPError as exc:
            raise SpotifyError(f"request failed: {exc}", kind="network") from exc

        status = response.status_code
        if status == 401 and retry:
            self._access_token = None  # token invalid - refresh and retry once
            return await self._request(method, path, params=params, json=json, retry=False)
        if status == 403:
            raise SpotifyError(
                "playback control failed (HTTP 403) - this usually means Spotify Premium is "
                f"required: {_message(response)}",
                kind="premium_required",
            )
        if status == 404:
            raise SpotifyError(
                "no active Spotify device - open Spotify on a phone, desktop, or web player first",
                kind="no_device",
            )
        if status == 429:
            raise SpotifyError("Spotify rate-limited us", kind="api_error")
        if status >= 400:
            raise SpotifyError(
                f"Spotify API error (HTTP {status}): {_message(response)}", kind="api_error"
            )
        if status == 204 or not response.content:
            return {}
        return dict(response.json())

    async def search_track(self, query: str) -> Track:
        data = await self._request(
            "GET", "/search",
            params={"q": query, "type": "track", "limit": 1, "market": self._market},
        )
        items = data.get("tracks", {}).get("items", [])
        if not items:
            raise SpotifyError(f"no track found for {query!r}", kind="not_found")
        item = items[0]
        artists = ", ".join(a.get("name", "") for a in item.get("artists", []))
        return Track(uri=str(item["uri"]), name=str(item.get("name", "")), artist=artists)

    async def resume(self) -> None:
        await self._request("PUT", "/me/player/play")

    async def play_uri(self, uri: str) -> None:
        await self._request("PUT", "/me/player/play", json={"uris": [uri]})

    async def pause(self) -> None:
        await self._request("PUT", "/me/player/pause")

    async def next_track(self) -> None:
        await self._request("POST", "/me/player/next")


def _message(response: Any) -> str:
    try:
        return str(response.json().get("error", {}).get("message", "")) or response.text[:120]
    except Exception:
        return str(response.text)[:120]


def _httpx() -> Any:
    try:
        import httpx
    except ImportError as exc:
        raise SpotifyError(
            "Spotify needs httpx (the 'spotify' extra)", kind="backend_missing"
        ) from exc
    return httpx
