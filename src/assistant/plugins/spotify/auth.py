"""Spotify OAuth 2.0 (Authorization Code flow).

Official endpoints: the user authorizes once in a browser (authorize_url),
we exchange the code for tokens, and thereafter refresh the short-lived
access token from a stored refresh token. The refresh token is persisted in
Phase-6 secret storage - never on disk in plaintext.
"""

from __future__ import annotations

import base64
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlencode

from assistant.plugins.spotify.errors import SpotifyError

AUTHORIZE_URL = "https://accounts.spotify.com/authorize"
TOKEN_URL = "https://accounts.spotify.com/api/token"
# Least-privilege: control playback + read player state (for search-and-play).
SCOPES = "user-modify-playback-state user-read-playback-state"


@dataclass(frozen=True)
class SpotifyCredentials:
    client_id: str
    client_secret: str


@dataclass(frozen=True)
class TokenResponse:
    access_token: str
    expires_in: int
    refresh_token: str | None = None


def authorize_url(creds: SpotifyCredentials, redirect_uri: str, *, state: str = "atlas") -> str:
    query = urlencode(
        {
            "client_id": creds.client_id,
            "response_type": "code",
            "redirect_uri": redirect_uri,
            "scope": SCOPES,
            "state": state,
        }
    )
    return f"{AUTHORIZE_URL}?{query}"


def _basic_auth(creds: SpotifyCredentials) -> str:
    raw = f"{creds.client_id}:{creds.client_secret}".encode()
    return "Basic " + base64.b64encode(raw).decode("ascii")


async def _post_token(creds: SpotifyCredentials, form: dict[str, str]) -> TokenResponse:
    httpx = _httpx()
    headers = {
        "Authorization": _basic_auth(creds),
        "Content-Type": "application/x-www-form-urlencoded",
    }
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            response = await client.post(TOKEN_URL, data=form, headers=headers)
    except httpx.HTTPError as exc:
        raise SpotifyError(f"token request failed: {exc}", kind="network") from exc
    if response.status_code >= 400:
        raise SpotifyError(
            f"token request failed (HTTP {response.status_code}): {response.text[:200]}",
            kind="api_error",
        )
    data: dict[str, Any] = response.json()
    return TokenResponse(
        access_token=str(data["access_token"]),
        expires_in=int(data.get("expires_in", 3600)),
        refresh_token=data.get("refresh_token"),
    )


async def exchange_code(creds: SpotifyCredentials, code: str, redirect_uri: str) -> TokenResponse:
    return await _post_token(
        creds, {"grant_type": "authorization_code", "code": code, "redirect_uri": redirect_uri}
    )


async def refresh_access_token(creds: SpotifyCredentials, refresh_token: str) -> TokenResponse:
    return await _post_token(
        creds, {"grant_type": "refresh_token", "refresh_token": refresh_token}
    )


def _httpx() -> Any:
    try:
        import httpx
    except ImportError as exc:
        raise SpotifyError(
            "Spotify needs httpx (the 'spotify' extra)", kind="backend_missing"
        ) from exc
    return httpx
