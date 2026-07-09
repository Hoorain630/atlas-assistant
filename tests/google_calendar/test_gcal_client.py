"""Google Calendar client: list/create + token refresh + error mapping (mocked)."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from gcal_http_fakes import FakeResponse, install_httpx

import assistant.plugins.google_calendar.client as client_mod
from assistant.plugins.google_calendar.auth import GoogleCredentials, TokenResponse
from assistant.plugins.google_calendar.client import GoogleCalendarClient
from assistant.plugins.google_calendar.errors import GoogleCalendarError

CREDS = GoogleCredentials("id", "secret")


@pytest.fixture(autouse=True)
def _no_real_token(monkeypatch: pytest.MonkeyPatch) -> None:
    async def fake_refresh(creds: GoogleCredentials, refresh_token: str) -> TokenResponse:
        return TokenResponse(access_token="AT", expires_in=3600)

    monkeypatch.setattr(client_mod, "refresh_access_token", fake_refresh)


def _client() -> GoogleCalendarClient:
    return GoogleCalendarClient(CREDS, "RT", calendar_id="primary")


async def test_list_events_parses_items(monkeypatch: pytest.MonkeyPatch) -> None:
    def handler(method: str, url: str, body: dict) -> FakeResponse:
        assert method == "GET" and "/calendars/primary/events" in url
        assert body["params"]["singleEvents"] == "true"
        return FakeResponse(200, {"items": [
            {
                "id": "e1", "summary": "Standup", "location": "Zoom",
                "start": {"dateTime": "2030-01-01T09:00:00+00:00"},
                "end": {"dateTime": "2030-01-01T09:15:00Z"},
                "htmlLink": "https://cal/e1",
            }
        ]})

    install_httpx(monkeypatch, client_mod, handler)
    events = await _client().list_events()
    assert len(events) == 1
    assert events[0].summary == "Standup"
    assert events[0].start == datetime(2030, 1, 1, 9, 0, tzinfo=UTC)
    assert events[0].end == datetime(2030, 1, 1, 9, 15, tzinfo=UTC)  # 'Z' normalized


async def test_create_event_sends_body(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict = {}

    def handler(method: str, url: str, body: dict) -> FakeResponse:
        seen["method"], seen["json"] = method, body["json"]
        return FakeResponse(200, {"id": "new", "summary": body["json"]["summary"],
                                  "start": body["json"]["start"], "end": body["json"]["end"]})

    install_httpx(monkeypatch, client_mod, handler)
    start = datetime(2030, 5, 1, 15, 0, tzinfo=UTC)
    end = datetime(2030, 5, 1, 16, 0, tzinfo=UTC)
    event = await _client().create_event(summary="Lunch", start=start, end=end)
    assert seen["method"] == "POST"
    assert seen["json"]["summary"] == "Lunch"
    assert seen["json"]["start"]["dateTime"].startswith("2030-05-01T15:00")
    assert event.summary == "Lunch"


async def test_permission_denied(monkeypatch: pytest.MonkeyPatch) -> None:
    payload = {"error": {"code": 403, "message": "insufficient scope"}}
    install_httpx(monkeypatch, client_mod, lambda *a: FakeResponse(403, payload))
    with pytest.raises(GoogleCalendarError) as exc:
        await _client().list_events()
    assert exc.value.kind == "permission_denied"


async def test_not_found(monkeypatch: pytest.MonkeyPatch) -> None:
    install_httpx(
        monkeypatch, client_mod, lambda *a: FakeResponse(404, {"error": {"message": "x"}})
    )
    with pytest.raises(GoogleCalendarError) as exc:
        await _client().list_events()
    assert exc.value.kind == "not_found"


async def test_401_refreshes_and_retries(monkeypatch: pytest.MonkeyPatch) -> None:
    attempts = {"n": 0}

    def handler(method: str, url: str, body: dict) -> FakeResponse:
        attempts["n"] += 1
        return FakeResponse(401) if attempts["n"] == 1 else FakeResponse(200, {"items": []})

    install_httpx(monkeypatch, client_mod, handler)
    assert await _client().list_events() == []
    assert attempts["n"] == 2
