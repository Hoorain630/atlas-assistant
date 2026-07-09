"""Google Calendar login refuses (cleanly) when credentials aren't stored."""

from __future__ import annotations

import pytest

import assistant.plugins.google_calendar.login as login
from assistant.core.config import GoogleCalendarSettings


def test_no_credentials_returns_error_code(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(login, "resolve_api_key", lambda _name: None)
    code = login.run_login(GoogleCalendarSettings(), store=object())  # type: ignore[arg-type]
    assert code == 2
    assert "secrets set GOOGLE_CLIENT_ID" in capsys.readouterr().out
