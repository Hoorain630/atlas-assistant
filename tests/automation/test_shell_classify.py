"""Shell command classification: allow-list + operator detection."""

from __future__ import annotations

import pytest

from assistant.automation.shell import classify_command

_ALLOW = ("dir", "ipconfig", "git", "echo")


def test_allowlisted_simple_command_runs_without_override() -> None:
    result = classify_command("ipconfig /all", _ALLOW)
    assert result.base == "ipconfig"
    assert result.allowed_without_override is True


def test_unlisted_command_needs_override() -> None:
    result = classify_command("format C:", _ALLOW)
    assert result.allowed_without_override is False
    assert "allow-list" in result.reason


@pytest.mark.parametrize(
    "command",
    [
        "dir & del x",      # chaining
        "dir | findstr y",  # pipe
        "echo hi > out.txt",  # redirect
        "dir && rmdir z",   # and-chain
        "echo $(whoami)",   # substitution
    ],
)
def test_control_operators_force_override(command: str) -> None:
    result = classify_command(command, _ALLOW)
    assert result.allowed_without_override is False
    assert "operator" in result.reason


def test_path_and_exe_are_normalized_for_the_allowlist() -> None:
    result = classify_command(r"C:\Windows\System32\ipconfig.exe /all", _ALLOW)
    assert result.base == "ipconfig"
    assert result.allowed_without_override is True


def test_empty_command_is_not_allowed() -> None:
    assert classify_command("   ", _ALLOW).allowed_without_override is False
