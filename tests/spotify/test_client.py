"""Spotify Web API client: search + playback, with token refresh and errors mocked."""

from __future__ import annotations

import pytest
from spotify_http_fakes import FakeResponse, install_httpx

import assistant.plugins.spotify.client as client_mod
from assistant.plugins.spotify.auth import SpotifyCredentials, TokenResponse
from assistant.plugins.spotify.client import SpotifyClient
from assistant.plugins.spotify.errors import SpotifyError

CREDS = SpotifyCredentials("id", "secret")


@pytest.fixture(autouse=True)
def _no_real_token(monkeypatch: pytest.MonkeyPatch) -> None:
    async def fake_refresh(creds: SpotifyCredentials, refresh_token: str) -> TokenResponse:
        return TokenResponse(access_token="AT", expires_in=3600)

    monkeypatch.setattr(client_mod, "refresh_access_token", fake_refresh)


def _client() -> SpotifyClient:
    return SpotifyClient(CREDS, "RT", market="US")


async def test_search_track(monkeypatch: pytest.MonkeyPatch) -> None:
    def handler(method: str, url: str, body: dict) -> FakeResponse:
        assert "/search" in url and body["params"]["q"] == "hello"
        return FakeResponse(200, {"tracks": {"items": [
            {"uri": "spotify:track:1", "name": "Hello", "artists": [{"name": "Adele"}]}
        ]}})

    install_httpx(monkeypatch, client_mod, handler)
    track = await _client().search_track("hello")
    assert track.uri == "spotify:track:1"
    assert track.label() == "Hello - Adele"


async def test_search_no_results(monkeypatch: pytest.MonkeyPatch) -> None:
    install_httpx(monkeypatch, client_mod, lambda *a: FakeResponse(200, {"tracks": {"items": []}}))
    with pytest.raises(SpotifyError) as exc:
        await _client().search_track("zzz")
    assert exc.value.kind == "not_found"


async def test_play_uri_sends_body(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict = {}

    def handler(method: str, url: str, body: dict) -> FakeResponse:
        seen["method"], seen["url"], seen["json"] = method, url, body["json"]
        return FakeResponse(204)

    install_httpx(monkeypatch, client_mod, handler)
    await _client().play_uri("spotify:track:1")
    assert seen["method"] == "PUT" and seen["url"].endswith("/me/player/play")
    assert seen["json"] == {"uris": ["spotify:track:1"]}


async def test_pause_and_next(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[str, str]] = []

    def handler(method: str, url: str, body: dict) -> FakeResponse:
        calls.append((method, url.rsplit("/v1", 1)[-1]))
        return FakeResponse(204)

    install_httpx(monkeypatch, client_mod, handler)
    client = _client()
    await client.pause()
    await client.next_track()
    assert calls == [("PUT", "/me/player/pause"), ("POST", "/me/player/next")]


async def test_premium_required(monkeypatch: pytest.MonkeyPatch) -> None:
    payload = {"error": {"status": 403, "message": "Player command failed: Premium required"}}
    install_httpx(monkeypatch, client_mod, lambda *a: FakeResponse(403, payload))
    with pytest.raises(SpotifyError) as exc:
        await _client().resume()
    assert exc.value.kind == "premium_required"


async def test_no_active_device(monkeypatch: pytest.MonkeyPatch) -> None:
    install_httpx(
        monkeypatch, client_mod, lambda *a: FakeResponse(404, {"error": {"message": "x"}})
    )
    with pytest.raises(SpotifyError) as exc:
        await _client().pause()
    assert exc.value.kind == "no_device"


async def test_401_refreshes_and_retries(monkeypatch: pytest.MonkeyPatch) -> None:
    attempts = {"n": 0}

    def handler(method: str, url: str, body: dict) -> FakeResponse:
        attempts["n"] += 1
        return FakeResponse(401) if attempts["n"] == 1 else FakeResponse(204)

    install_httpx(monkeypatch, client_mod, handler)
    await _client().pause()  # first 401 -> refresh -> retry -> 204
    assert attempts["n"] == 2
