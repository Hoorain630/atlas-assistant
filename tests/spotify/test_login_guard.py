"""Spotify login refuses (cleanly) when credentials aren't stored."""

from __future__ import annotations

import pytest

import assistant.plugins.spotify.login as login
from assistant.core.config import SpotifySettings


def test_no_credentials_returns_error_code(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(login, "resolve_api_key", lambda _name: None)
    # A missing-creds run must exit early (code 2) - never open a browser/server.
    code = login.run_login(SpotifySettings(), store=object())  # type: ignore[arg-type]
    assert code == 2
    assert "secrets set SPOTIFY_CLIENT_ID" in capsys.readouterr().out
