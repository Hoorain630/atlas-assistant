"""Google OAuth token exchange/refresh + authorize URL, against a fake httpx."""

from __future__ import annotations

import pytest
from gcal_http_fakes import FakeResponse, install_httpx

import assistant.plugins.google_calendar.auth as auth
from assistant.plugins.google_calendar.auth import GoogleCredentials
from assistant.plugins.google_calendar.errors import GoogleCalendarError

CREDS = GoogleCredentials("client-id", "client-secret")


def test_authorize_url_requests_offline_refresh_token() -> None:
    url = auth.authorize_url(CREDS, "http://127.0.0.1:8766/callback")
    assert url.startswith("https://accounts.google.com/o/oauth2/v2/auth?")
    assert "access_type=offline" in url
    assert "prompt=consent" in url
    assert "calendar.events" in url


async def test_exchange_code(monkeypatch: pytest.MonkeyPatch) -> None:
    def handler(method: str, url: str, body: dict) -> FakeResponse:
        assert method == "POST" and url == auth.TOKEN_URL
        assert body["data"]["grant_type"] == "authorization_code"
        assert body["data"]["client_secret"] == "client-secret"  # in body, not Basic auth
        return FakeResponse(200, {"access_token": "AT", "refresh_token": "RT", "expires_in": 3599})

    install_httpx(monkeypatch, auth, handler)
    token = await auth.exchange_code(CREDS, "the-code", "http://cb")
    assert token.access_token == "AT" and token.refresh_token == "RT"


async def test_refresh_access_token(monkeypatch: pytest.MonkeyPatch) -> None:
    def handler(method: str, url: str, body: dict) -> FakeResponse:
        assert body["data"]["grant_type"] == "refresh_token"
        return FakeResponse(200, {"access_token": "AT2", "expires_in": 3599})

    install_httpx(monkeypatch, auth, handler)
    token = await auth.refresh_access_token(CREDS, "RT")
    assert token.access_token == "AT2" and token.refresh_token is None


async def test_token_http_error(monkeypatch: pytest.MonkeyPatch) -> None:
    install_httpx(monkeypatch, auth, lambda *a: FakeResponse(400, text="invalid_grant"))
    with pytest.raises(GoogleCalendarError) as exc:
        await auth.refresh_access_token(CREDS, "bad")
    assert exc.value.kind == "api_error"
