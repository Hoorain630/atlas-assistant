"""Audit-log JSONL reader."""

from __future__ import annotations

import json
from pathlib import Path

from assistant.desktop.audit_read import read_audit


def _write(path: Path, records: list[dict]) -> None:
    path.write_text("\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8")


def test_parses_records(tmp_path: Path) -> None:
    path = tmp_path / "audit.jsonl"
    _write(
        path,
        [
            {"ts": "2026-07-09T10:00:00", "event": "plugin.execute", "action": "file_ops",
             "decision": "allowed", "outcome": "completed", "confirmed_by": "user"},
            {"ts": "2026-07-09T10:01:00", "event": "plugin.execute", "action": "shell",
             "decision": "confirm_unavailable", "outcome": "blocked", "confirmed_by": None},
        ],
    )
    entries = read_audit(path, limit=10)
    assert len(entries) == 2
    assert entries[0].action == "file_ops"
    assert entries[0].summary == "file_ops: allowed/completed by user"
    assert entries[1].confirmed_by == ""  # None normalized


def test_skips_malformed_lines(tmp_path: Path) -> None:
    path = tmp_path / "audit.jsonl"
    path.write_text('not json\n{"action": "ok", "decision": "allowed"}\n', encoding="utf-8")
    entries = read_audit(path, limit=10)
    assert len(entries) == 1
    assert entries[0].action == "ok"


def test_missing_file(tmp_path: Path) -> None:
    assert read_audit(tmp_path / "none.jsonl") == []
