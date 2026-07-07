"""Confirmation gating for the high-risk plugins, through the real registry.

These are the security-critical proofs: high-risk *actions* pause for
confirmation and never execute without it, safe actions of the same plugin
do not, and the shell allow-list holds even after approval. Everything runs
through the real PluginRegistry (which does the gating) with the OS calls
mocked so nothing touches the machine.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest
from conftest import InlineRunner

from assistant.automation import file_ops, power_ops, process_ops
from assistant.automation import shell as shell_ops
from assistant.core.bus import EventBus
from assistant.llm.types import ToolCall
from assistant.plugins.api import PluginMetadata, Risk
from assistant.plugins.builtin.file_ops import FileOpsPlugin
from assistant.plugins.builtin.power import PowerPlugin
from assistant.plugins.builtin.process_control import ProcessControlPlugin
from assistant.plugins.builtin.shell import ShellPlugin
from assistant.plugins.registry import PluginRegistry
from assistant.security.audit import AuditLog
from assistant.security.confirm import ConfirmationRequest


class ScriptedConfirmer:
    def __init__(self, *, approve: bool) -> None:
        self._approve = approve
        self.asked: list[ConfirmationRequest] = []

    async def confirm(self, request: ConfirmationRequest) -> bool:
        self.asked.append(request)
        return self._approve


@pytest.fixture
async def bus() -> AsyncIterator[EventBus]:
    event_bus = EventBus()
    yield event_bus
    await event_bus.aclose()


def _registry(
    bus: EventBus, tmp_path: Path, *, confirmer: ScriptedConfirmer | None
) -> tuple[PluginRegistry, Path]:
    audit_path = tmp_path / "audit.jsonl"
    registry = PluginRegistry(bus=bus, audit=AuditLog(audit_path))
    if confirmer is not None:
        registry.set_confirmer(confirmer)
    return registry, audit_path


def _audit(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


async def _drain(bus: EventBus) -> None:
    await asyncio.sleep(0.02)


# -- FILES: delete always confirms; search never does -------------------------


async def test_delete_without_confirmer_never_executes(
    bus: EventBus, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    deleted: list[str] = []
    monkeypatch.setattr(file_ops, "delete_path", lambda path, recursive=False: deleted.append(path))
    registry, audit_path = _registry(bus, tmp_path, confirmer=None)  # no channel at all
    registry.register(FileOpsPlugin(InlineRunner(), search_max_results=10))

    result = await registry.execute(
        ToolCall(id="d1", name="file_ops", arguments={"action": "delete", "path": "C:/data/x"})
    )
    await _drain(bus)

    assert deleted == []  # the proof: delete never ran
    assert "requires user confirmation" in result.content
    assert _audit(audit_path)[-1]["decision"] == "confirm_unavailable"


async def test_delete_denied_never_executes(
    bus: EventBus, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    deleted: list[str] = []
    monkeypatch.setattr(file_ops, "delete_path", lambda path, recursive=False: deleted.append(path))
    confirmer = ScriptedConfirmer(approve=False)
    registry, _ = _registry(bus, tmp_path, confirmer=confirmer)
    registry.register(FileOpsPlugin(InlineRunner(), search_max_results=10))

    result = await registry.execute(
        ToolCall(id="d2", name="file_ops", arguments={"action": "delete", "path": "x"})
    )

    assert deleted == []  # denied -> never ran
    assert len(confirmer.asked) == 1
    assert confirmer.asked[0].risk == "dangerous"
    assert "not approved" in result.content


async def test_delete_approved_executes_and_is_audited(
    bus: EventBus, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    deleted: list[str] = []
    monkeypatch.setattr(
        file_ops, "delete_path", lambda path, recursive=False: deleted.append(path) or "deleted"
    )
    registry, audit_path = _registry(bus, tmp_path, confirmer=ScriptedConfirmer(approve=True))
    registry.register(FileOpsPlugin(InlineRunner(), search_max_results=10))

    await registry.execute(
        ToolCall(id="d3", name="file_ops", arguments={"action": "delete", "path": "x"})
    )
    await _drain(bus)

    assert deleted == ["x"]  # approved -> ran exactly once
    entry = _audit(audit_path)[-1]
    assert entry["decision"] == "allowed" and entry["confirmed_by"] == "user"


async def test_search_does_not_require_confirmation(
    bus: EventBus, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(file_ops, "search_files", lambda root, pattern, max_results: ["hit.txt"])
    registry, _ = _registry(bus, tmp_path, confirmer=None)  # no confirmer available
    registry.register(FileOpsPlugin(InlineRunner(), search_max_results=10))

    result = await registry.execute(
        ToolCall(
            id="s1",
            name="file_ops",
            arguments={"action": "search", "root": ".", "pattern": "*"},
        )
    )

    assert "hit.txt" in result.content  # ran despite no confirmer (per-action risk = safe)


async def test_move_requires_confirmation(
    bus: EventBus, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    moved: list[tuple[str, str]] = []
    monkeypatch.setattr(file_ops, "move_path", lambda s, d: moved.append((s, d)))
    registry, _ = _registry(bus, tmp_path, confirmer=None)
    registry.register(FileOpsPlugin(InlineRunner(), search_max_results=10))

    result = await registry.execute(
        ToolCall(
            id="m1",
            name="file_ops",
            arguments={"action": "move", "source": "a", "destination": "b"},
        )
    )

    assert moved == []  # move is confirm-tier; no confirmer -> blocked
    assert "requires user confirmation" in result.content


# -- PROCESSES: kill confirms; list/focus do not ------------------------------


async def test_kill_without_confirmer_never_executes(
    bus: EventBus, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    killed: list[str] = []
    monkeypatch.setattr(process_ops, "kill_process", lambda target: killed.append(target))
    registry, _ = _registry(bus, tmp_path, confirmer=None)
    registry.register(ProcessControlPlugin(InlineRunner()))

    result = await registry.execute(
        ToolCall(id="k1", name="processes", arguments={"action": "kill", "target": "notepad"})
    )

    assert killed == []
    assert "requires user confirmation" in result.content


async def test_kill_approved_executes(
    bus: EventBus, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    killed: list[str] = []
    monkeypatch.setattr(
        process_ops, "kill_process", lambda target: killed.append(target) or f"killed {target}"
    )
    registry, _ = _registry(bus, tmp_path, confirmer=ScriptedConfirmer(approve=True))
    registry.register(ProcessControlPlugin(InlineRunner()))

    await registry.execute(
        ToolCall(id="k2", name="processes", arguments={"action": "kill", "target": "1234"})
    )
    assert killed == ["1234"]


async def test_process_list_does_not_confirm(
    bus: EventBus, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(process_ops, "list_processes", lambda name_filter=None: [])
    registry, _ = _registry(bus, tmp_path, confirmer=None)
    registry.register(ProcessControlPlugin(InlineRunner()))

    result = await registry.execute(
        ToolCall(id="l1", name="processes", arguments={"action": "list"})
    )
    assert "No matching processes" in result.content  # ran without a confirmer


# -- POWER: state changes confirm + schedule countdown; cancel is safe --------


async def test_shutdown_without_confirmer_never_fires(
    bus: EventBus, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    scheduled: list[int] = []
    monkeypatch.setattr(
        power_ops, "schedule_shutdown", lambda delay, msg: scheduled.append(delay) or "ok"
    )
    registry, _ = _registry(bus, tmp_path, confirmer=None)
    registry.register(PowerPlugin(InlineRunner(), countdown_seconds=30))

    result = await registry.execute(
        ToolCall(id="p1", name="power", arguments={"action": "shutdown"})
    )
    assert scheduled == []  # never scheduled without confirmation
    assert "requires user confirmation" in result.content


async def test_shutdown_approved_schedules_cancellable_countdown(
    bus: EventBus, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    scheduled: list[int] = []
    monkeypatch.setattr(
        power_ops,
        "schedule_shutdown",
        lambda delay, msg: scheduled.append(delay)
        or f"shutting down in {delay}s - use action='cancel' to abort",
    )
    registry, _ = _registry(bus, tmp_path, confirmer=ScriptedConfirmer(approve=True))
    registry.register(PowerPlugin(InlineRunner(), countdown_seconds=45))

    result = await registry.execute(
        ToolCall(id="p2", name="power", arguments={"action": "shutdown"})
    )
    assert scheduled == [45]  # scheduled with the configured countdown
    assert "cancel" in result.content.lower()  # tells the user it is cancellable


async def test_power_cancel_is_safe_and_runs_without_confirmer(
    bus: EventBus, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cancelled: list[bool] = []
    monkeypatch.setattr(power_ops, "cancel_pending", lambda: cancelled.append(True) or "cancelled")
    registry, _ = _registry(bus, tmp_path, confirmer=None)
    registry.register(PowerPlugin(InlineRunner(), countdown_seconds=30))

    result = await registry.execute(
        ToolCall(id="p3", name="power", arguments={"action": "cancel"})
    )
    assert cancelled == [True]  # cancelling a shutdown is always allowed
    assert "cancelled" in result.content


async def test_restart_denied_never_fires(
    bus: EventBus, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fired: list[int] = []
    monkeypatch.setattr(power_ops, "schedule_restart", lambda delay, msg: fired.append(delay))
    registry, _ = _registry(bus, tmp_path, confirmer=ScriptedConfirmer(approve=False))
    registry.register(PowerPlugin(InlineRunner(), countdown_seconds=30))

    await registry.execute(ToolCall(id="p4", name="power", arguments={"action": "restart"}))
    assert fired == []


# -- SHELL: allow-list holds even after approval; full command logged ---------


def _shell_registry(
    bus: EventBus, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, approve: bool
) -> tuple[PluginRegistry, Path, list[str]]:
    ran: list[str] = []
    monkeypatch.setattr(
        shell_ops,
        "run_shell",
        lambda command, kind="cmd", timeout=30.0: ran.append(command)
        or shell_ops.ShellResult(0, "output", ""),
    )
    registry, audit_path = _registry(bus, tmp_path, confirmer=ScriptedConfirmer(approve=approve))
    registry.register(
        ShellPlugin(InlineRunner(), allowlist=("dir", "ipconfig"), timeout_seconds=30.0)
    )
    return registry, audit_path, ran


async def test_shell_allowlisted_approved_runs_and_logs_full_command(
    bus: EventBus, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    registry, audit_path, ran = _shell_registry(bus, tmp_path, monkeypatch, approve=True)

    await registry.execute(
        ToolCall(id="sh1", name="shell", arguments={"command": "ipconfig /all"})
    )
    await _drain(bus)

    assert ran == ["ipconfig /all"]
    # The full command is logged in the audit trail on every attempt.
    assert _audit(audit_path)[-1]["params"]["command"] == "ipconfig /all"


async def test_shell_without_confirmer_never_runs(
    bus: EventBus, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ran: list[str] = []
    monkeypatch.setattr(
        shell_ops, "run_shell", lambda command, kind="cmd", timeout=30.0: ran.append(command)
    )
    registry, _ = _registry(bus, tmp_path, confirmer=None)
    registry.register(
        ShellPlugin(InlineRunner(), allowlist=("dir",), timeout_seconds=30.0)
    )

    result = await registry.execute(
        ToolCall(id="sh2", name="shell", arguments={"command": "dir"})
    )
    assert ran == []  # shell always confirms
    assert "requires user confirmation" in result.content


async def test_shell_unlisted_refused_even_after_approval(
    bus: EventBus, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    registry, _, ran = _shell_registry(bus, tmp_path, monkeypatch, approve=True)

    result = await registry.execute(
        ToolCall(id="sh3", name="shell", arguments={"command": "format C:"})
    )
    assert ran == []  # allow-list is a second gate beyond confirmation
    assert "allow_unlisted" in result.content


async def test_shell_unlisted_runs_with_explicit_override(
    bus: EventBus, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    registry, _, ran = _shell_registry(bus, tmp_path, monkeypatch, approve=True)

    await registry.execute(
        ToolCall(
            id="sh4",
            name="shell",
            arguments={"command": "curl https://example.com", "allow_unlisted": True},
        )
    )
    assert ran == ["curl https://example.com"]


async def test_shell_chained_command_refused_without_override(
    bus: EventBus, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    registry, _, ran = _shell_registry(bus, tmp_path, monkeypatch, approve=True)

    result = await registry.execute(
        ToolCall(id="sh5", name="shell", arguments={"command": "dir & del important.txt"})
    )
    assert ran == []  # allow-listed base 'dir', but the '&' chain forces override
    assert "allow_unlisted" in result.content


# -- registry per-action risk resolution (fail-closed) ------------------------


class _RiskForPlugin:
    def __init__(self, risk_map: dict[str, Risk]) -> None:
        self.metadata = PluginMetadata(name="risky", description="d", risk="dangerous")
        self.parameters = {"type": "object", "properties": {}, "additionalProperties": False}
        self._risk_map = risk_map
        self.executed = False

    def risk_for(self, arguments: Any) -> Risk:
        key = str(arguments.get("action", ""))
        if key == "raise":
            raise RuntimeError("risk_for blew up")
        if key == "junk":
            return "totally-invalid"  # type: ignore[return-value]
        return self._risk_map.get(key, "dangerous")

    async def execute(self, arguments: Any) -> str:
        self.executed = True
        return "ran"


async def test_registry_consults_risk_for(bus: EventBus, tmp_path: Path) -> None:
    plugin = _RiskForPlugin({"cheap": "safe", "pricey": "dangerous"})
    registry, _ = _registry(bus, tmp_path, confirmer=None)
    registry.register(plugin)  # type: ignore[arg-type]

    # safe action runs with no confirmer...
    assert (
        await registry.execute(ToolCall(id="r1", name="risky", arguments={"action": "cheap"}))
    ).content == "ran"
    # ...dangerous action is blocked.
    plugin.executed = False
    result = await registry.execute(
        ToolCall(id="r2", name="risky", arguments={"action": "pricey"})
    )
    assert plugin.executed is False
    assert "requires user confirmation" in result.content


@pytest.mark.parametrize("action", ["raise", "junk"])
async def test_risk_for_failure_is_treated_as_dangerous(
    bus: EventBus, tmp_path: Path, action: str
) -> None:
    plugin = _RiskForPlugin({})
    registry, _ = _registry(bus, tmp_path, confirmer=None)  # no confirmer -> dangerous is blocked
    registry.register(plugin)  # type: ignore[arg-type]

    result = await registry.execute(
        ToolCall(id="rf", name="risky", arguments={"action": action})
    )
    assert plugin.executed is False  # fail-closed: never runs
    assert "requires user confirmation" in result.content
