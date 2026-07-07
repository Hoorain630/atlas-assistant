"""Facade tests for the pure-logic paths (no OS backend required)."""

from __future__ import annotations

import pytest

from assistant.automation import system_ops
from assistant.automation.errors import AutomationError


def test_missing_backend_is_reported_with_pip_name() -> None:
    with pytest.raises(AutomationError) as excinfo:
        system_ops._imp("definitely_not_a_real_module_xyz", "ghost-package")
    assert excinfo.value.kind == "backend_missing"
    assert "ghost-package" in str(excinfo.value)


def test_launch_app_rejects_empty_and_shell_metacharacters() -> None:
    with pytest.raises(AutomationError) as empty:
        system_ops.launch_app("   ")
    assert empty.value.kind == "invalid_input"

    with pytest.raises(AutomationError) as injected:
        system_ops.launch_app("notepad & del data")
    assert injected.value.kind == "invalid_input"


def test_open_url_rejects_non_http_schemes() -> None:
    for bad in ("file:///c:/secret.txt", "javascript:alert(1)", "ftp://host/x"):
        with pytest.raises(AutomationError) as excinfo:
            system_ops.open_url(bad)
        assert excinfo.value.kind == "invalid_input"


def test_open_url_opens_http_urls(monkeypatch: pytest.MonkeyPatch) -> None:
    opened: list[str] = []
    monkeypatch.setattr(
        system_ops.webbrowser, "open", lambda url: opened.append(url) or True
    )
    system_ops.open_url("https://example.com/path")
    assert opened == ["https://example.com/path"]


def test_open_url_reports_when_no_browser(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(system_ops.webbrowser, "open", lambda url: False)
    with pytest.raises(AutomationError) as excinfo:
        system_ops.open_url("https://example.com")
    assert excinfo.value.kind == "not_found"
