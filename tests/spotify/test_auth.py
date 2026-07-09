"""Spotify OAuth token exchange/refresh + authorize URL, against a fake httpx."""

from __future__ import annotations

import pytest
from spotify_http_fakes import FakeResponse, install_httpx

import assistant.plugins.spotify.auth as auth
from assistant.plugins.spotify.auth import SpotifyCredentials
from assistant.plugins.spotify.errors import SpotifyError

CREDS = SpotifyCredentials("client-id", "client-secret")


def test_authorize_url_has_scopes_and_params() -> None:
    url = auth.authorize_url(CREDS, "http://127.0.0.1:8765/callback")
    assert url.startswith("https://accounts.spotify.com/authorize?")
    assert "client_id=client-id" in url
    assert "response_type=code" in url
    assert "user-modify-playback-state" in url
    assert "user-read-playback-state" in url


async def test_exchange_code(monkeypatch: pytest.MonkeyPatch) -> None:
    def handler(method: str, url: str, body: dict) -> FakeResponse:
        assert method == "POST" and url.endswith("/api/token")
        assert body["data"]["grant_type"] == "authorization_code"
        return FakeResponse(200, {"access_token": "AT", "refresh_token": "RT", "expires_in": 3600})

    install_httpx(monkeypatch, auth, handler)
    token = await auth.exchange_code(CREDS, "the-code", "http://cb")
    assert token.access_token == "AT"
    assert token.refresh_token == "RT"
    assert token.expires_in == 3600


async def test_refresh_access_token(monkeypatch: pytest.MonkeyPatch) -> None:
    def handler(method: str, url: str, body: dict) -> FakeResponse:
        assert body["data"]["grant_type"] == "refresh_token"
        return FakeResponse(200, {"access_token": "AT2", "expires_in": 3600})

    install_httpx(monkeypatch, auth, handler)
    token = await auth.refresh_access_token(CREDS, "RT")
    assert token.access_token == "AT2"
    assert token.refresh_token is None  # Spotify often omits it on refresh


async def test_token_http_error(monkeypatch: pytest.MonkeyPatch) -> None:
    install_httpx(monkeypatch, auth, lambda *a: FakeResponse(400, text="invalid_grant"))
    with pytest.raises(SpotifyError) as exc:
        await auth.refresh_access_token(CREDS, "bad")
    assert exc.value.kind == "api_error"
