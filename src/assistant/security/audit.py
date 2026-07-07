"""Append-only structured audit log.

One JSON object per line in ``data/audit.jsonl``: who (OS user, host,
config profile), what (event + action), when (UTC), with what parameters
(sensitive values redacted), the policy/confirmation decision, the outcome,
and who confirmed. Every *attempted* action is recorded - including the
ones that never ran.

An audit write failure is logged loudly but never blocks the action:
availability of the assistant wins over completeness of the trail, and the
failure itself lands in the regular logs.
"""

from __future__ import annotations

import asyncio
import getpass
import json
import re
import socket
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from loguru import logger

_SENSITIVE_KEY = re.compile(r"key|token|secret|password|credential|authorization", re.IGNORECASE)
_REDACTED = "***REDACTED***"
_MAX_VALUE_CHARS = 200


def redact_arguments(params: Mapping[str, Any]) -> dict[str, str]:
    """Params made safe for the log: secrets masked, values clipped."""
    redacted: dict[str, str] = {}
    for key, value in params.items():
        if _SENSITIVE_KEY.search(str(key)):
            redacted[str(key)] = _REDACTED
            continue
        text = str(value)
        clipped = text[:_MAX_VALUE_CHARS] + ("..." if len(text) > _MAX_VALUE_CHARS else "")
        redacted[str(key)] = clipped
    return redacted


class AuditLog:
    """Writes structured audit entries as JSON lines."""

    def __init__(self, path: Path, *, enabled: bool = True, actor_profile: str = "default") -> None:
        self._path = path
        self._enabled = enabled
        self._actor = {
            "os_user": _safe(getpass.getuser),
            "host": _safe(socket.gethostname),
            "profile": actor_profile,
        }

    @property
    def path(self) -> Path:
        return self._path

    async def record(
        self,
        *,
        event: str,
        action: str,
        params: Mapping[str, Any],
        decision: str,
        outcome: str,
        call_id: str,
        confirmed_by: str | None = None,
        duration_ms: int | None = None,
        detail: str = "",
    ) -> None:
        """Append one entry. Never raises.

        Args:
            event: Category, e.g. ``"plugin.execute"``.
            action: The specific action, e.g. the tool name.
            params: Raw arguments; redacted before writing.
            decision: ``allowed`` | ``blocked`` | ``confirm_denied`` |
                ``confirm_timeout`` | ``confirm_unavailable`` | ``unknown_tool``.
            outcome: ``completed`` | ``error`` | ``timeout`` | ``blocked``.
            call_id: Correlates with bus events and LLM tool calls.
            confirmed_by: ``"user"`` when a human approved; None otherwise.
            duration_ms: Execution time, when the action actually ran.
            detail: Free-text reason / result preview.
        """
        if not self._enabled:
            return
        entry: dict[str, Any] = {
            "ts": datetime.now(UTC).isoformat(),
            "actor": self._actor,
            "event": event,
            "action": action,
            "call_id": call_id,
            "params": redact_arguments(params),
            "decision": decision,
            "outcome": outcome,
            "confirmed_by": confirmed_by,
            "duration_ms": duration_ms,
            "detail": detail,
        }
        try:
            line = json.dumps(entry, ensure_ascii=False, default=str)
            await asyncio.to_thread(self._append, line)
        except Exception:
            logger.opt(exception=True).error("AUDIT WRITE FAILED for action '{}'", action)

    def _append(self, line: str) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        with self._path.open("a", encoding="utf-8") as handle:
            handle.write(line + "\n")


def _safe(fn: Any) -> str:
    try:
        return str(fn())
    except Exception:  # pragma: no cover - environment-dependent
        return "unknown"
