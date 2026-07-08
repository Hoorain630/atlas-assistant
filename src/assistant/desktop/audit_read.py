"""Read the JSONL audit log for the dashboard and logs viewer."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from assistant.desktop.log_tail import tail_lines


@dataclass(frozen=True)
class AuditEntry:
    ts: str
    event: str
    action: str
    decision: str
    outcome: str
    confirmed_by: str
    detail: str

    @property
    def summary(self) -> str:
        who = f" by {self.confirmed_by}" if self.confirmed_by else ""
        return f"{self.action}: {self.decision}/{self.outcome}{who}"


def read_audit(path: Path, limit: int = 100) -> list[AuditEntry]:
    """Parse the last *limit* audit records (newest last)."""
    entries: list[AuditEntry] = []
    for line in tail_lines(path, limit):
        line = line.strip()
        if not line:
            continue
        try:
            raw = json.loads(line)
        except json.JSONDecodeError:
            continue
        entries.append(
            AuditEntry(
                ts=str(raw.get("ts", "")),
                event=str(raw.get("event", "")),
                action=str(raw.get("action", "?")),
                decision=str(raw.get("decision", "")),
                outcome=str(raw.get("outcome", "")),
                confirmed_by=str(raw.get("confirmed_by") or ""),
                detail=str(raw.get("detail") or ""),
            )
        )
    return entries
