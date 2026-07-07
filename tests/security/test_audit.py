"""Audit log tests: JSONL structure, secret redaction, resilience."""

from __future__ import annotations

import json
from pathlib import Path

from assistant.security.audit import AuditLog, redact_arguments


def test_redacts_sensitive_keys_and_clips_values() -> None:
    redacted = redact_arguments(
        {
            "api_key": "sk-secret",
            "AUTH_TOKEN": "bearer-xyz",
            "password": "hunter2",
            "expression": "2 + 2",
            "long": "x" * 500,
        }
    )
    assert redacted["api_key"] == "***REDACTED***"
    assert redacted["AUTH_TOKEN"] == "***REDACTED***"  # case-insensitive
    assert redacted["password"] == "***REDACTED***"
    assert redacted["expression"] == "2 + 2"  # non-sensitive kept
    assert redacted["long"].endswith("...") and len(redacted["long"]) < 500


async def test_record_writes_structured_jsonl(tmp_path: Path) -> None:
    audit = AuditLog(tmp_path / "audit.jsonl", actor_profile="dev")

    await audit.record(
        event="plugin.execute",
        action="calculator",
        params={"expression": "6*7"},
        decision="allowed",
        outcome="completed",
        call_id="call-1",
        confirmed_by=None,
        duration_ms=3,
        detail="6*7 = 42",
    )
    await audit.record(
        event="plugin.execute",
        action="shell",
        params={"command": "rm -rf /", "token": "secret"},
        decision="confirm_denied",
        outcome="blocked",
        call_id="call-2",
    )

    lines = (tmp_path / "audit.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2

    first = json.loads(lines[0])
    assert first["event"] == "plugin.execute"
    assert first["action"] == "calculator"
    assert first["decision"] == "allowed"
    assert first["outcome"] == "completed"
    assert first["call_id"] == "call-1"
    assert first["actor"]["profile"] == "dev"
    assert "os_user" in first["actor"] and "host" in first["actor"]
    assert first["ts"].endswith("+00:00")  # UTC ISO-8601

    second = json.loads(lines[1])
    assert second["decision"] == "confirm_denied"
    assert second["params"]["token"] == "***REDACTED***"  # secret never logged
    assert second["params"]["command"] == "rm -rf /"


async def test_disabled_audit_writes_nothing(tmp_path: Path) -> None:
    audit = AuditLog(tmp_path / "audit.jsonl", enabled=False)
    await audit.record(
        event="e", action="a", params={}, decision="allowed", outcome="completed", call_id="c"
    )
    assert not (tmp_path / "audit.jsonl").exists()


async def test_record_never_raises_on_write_failure(tmp_path: Path) -> None:
    # Point the log at a path whose parent is a file -> mkdir/open will fail.
    blocker = tmp_path / "blocker"
    blocker.write_text("i am a file", encoding="utf-8")
    audit = AuditLog(blocker / "audit.jsonl")

    # Must not raise - availability of the action beats completeness of the log.
    await audit.record(
        event="e", action="a", params={}, decision="allowed", outcome="completed", call_id="c"
    )
