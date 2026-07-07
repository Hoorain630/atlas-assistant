"""The three required proofs, at the registry chokepoint.

1. An allowed action runs.
2. A blocked action is rejected (and never executes).
3. A dangerous action without confirmation never executes.

Plus the confirmation lifecycle (approve / deny / timeout / unavailable),
all fail-closed, all audited.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator, Mapping
from pathlib import Path
from typing import Any

import pytest

from assistant.core.bus import EventBus
from assistant.llm.types import ToolCall
from assistant.plugins.api import PluginMetadata, Risk
from assistant.plugins.registry import PluginRegistry
from assistant.security.audit import AuditLog
from assistant.security.confirm import ConfirmationRequest
from assistant.security.policy import PermissionPolicy

_SCHEMA: Mapping[str, Any] = {"type": "object", "properties": {}, "additionalProperties": False}


class SpyPlugin:
    """Records whether it actually executed - the proof of enforcement."""

    def __init__(
        self, name: str, *, risk: Risk = "safe", permissions: tuple[str, ...] = ()
    ) -> None:
        self.metadata = PluginMetadata(
            name=name, description="spy", permissions=permissions, risk=risk
        )
        self.parameters = dict(_SCHEMA)
        self.executed = False

    async def execute(self, arguments: Mapping[str, Any]) -> str:
        self.executed = True
        return "did the thing"


class ScriptedConfirmer:
    def __init__(self, *, approve: bool = False, hang: bool = False) -> None:
        self._approve = approve
        self._hang = hang
        self.asked: list[ConfirmationRequest] = []

    async def confirm(self, request: ConfirmationRequest) -> bool:
        self.asked.append(request)
        if self._hang:
            await asyncio.sleep(60)
        return self._approve


@pytest.fixture
async def bus() -> AsyncIterator[EventBus]:
    event_bus = EventBus()
    yield event_bus
    await event_bus.aclose()


def _audit(tmp_path: Path) -> AuditLog:
    return AuditLog(tmp_path / "audit.jsonl")


def _entries(tmp_path: Path) -> list[dict[str, Any]]:
    path = tmp_path / "audit.jsonl"
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


# 1. ALLOWED ACTION RUNS ------------------------------------------------------


async def test_allowed_action_runs(bus: EventBus, tmp_path: Path) -> None:
    registry = PluginRegistry(
        bus=bus, policy=PermissionPolicy(allow=("database",)), audit=_audit(tmp_path)
    )
    plugin = SpyPlugin("notes", permissions=("database",))
    registry.register(plugin)

    result = await registry.execute(ToolCall(id="c1", name="notes", arguments={}))
    await asyncio.sleep(0.02)

    assert plugin.executed is True
    assert result.content == "did the thing"
    entry = _entries(tmp_path)[-1]
    assert entry["decision"] == "allowed" and entry["outcome"] == "completed"


# 2. BLOCKED ACTION IS REJECTED ----------------------------------------------


async def test_blocked_action_is_rejected_and_never_executes(
    bus: EventBus, tmp_path: Path
) -> None:
    registry = PluginRegistry(
        bus=bus,
        policy=PermissionPolicy(allow=("*",), block=("network",)),
        audit=_audit(tmp_path),
    )
    plugin = SpyPlugin("fetch", permissions=("network",))
    registry.register(plugin)

    result = await registry.execute(ToolCall(id="c2", name="fetch", arguments={}))
    await asyncio.sleep(0.02)

    assert plugin.executed is False  # the proof
    assert result.content.startswith("ERROR:")
    assert "blocked by the security policy" in result.content
    entry = _entries(tmp_path)[-1]
    assert entry["decision"] == "blocked" and entry["outcome"] == "blocked"


async def test_blocked_plugin_is_not_even_advertised(bus: EventBus) -> None:
    registry = PluginRegistry(bus=bus, policy=PermissionPolicy(allow=("*",), block=("network",)))
    registry.register(SpyPlugin("safe_tool", permissions=("database",)))
    registry.register(SpyPlugin("net_tool", permissions=("network",)))

    advertised = {spec.name for spec in registry.tool_specs()}
    assert advertised == {"safe_tool"}  # the model never learns net_tool exists


# 3. DANGEROUS ACTION WITHOUT CONFIRMATION NEVER EXECUTES ---------------------


async def test_dangerous_action_without_confirmer_never_executes(
    bus: EventBus, tmp_path: Path
) -> None:
    registry = PluginRegistry(bus=bus, audit=_audit(tmp_path))  # no confirmer set
    plugin = SpyPlugin("delete_everything", risk="dangerous")
    registry.register(plugin)

    result = await registry.execute(ToolCall(id="c3", name="delete_everything", arguments={}))
    await asyncio.sleep(0.02)

    assert plugin.executed is False  # the proof
    assert "requires user confirmation" in result.content
    entry = _entries(tmp_path)[-1]
    assert entry["decision"] == "confirm_unavailable"


async def test_dangerous_action_denied_never_executes(bus: EventBus) -> None:
    registry = PluginRegistry(bus=bus)
    registry.set_confirmer(ScriptedConfirmer(approve=False))
    plugin = SpyPlugin("delete_everything", risk="dangerous")
    registry.register(plugin)

    result = await registry.execute(ToolCall(id="c4", name="delete_everything", arguments={}))

    assert plugin.executed is False
    assert "not approved" in result.content


async def test_dangerous_action_approved_executes(bus: EventBus, tmp_path: Path) -> None:
    registry = PluginRegistry(bus=bus, audit=_audit(tmp_path))
    confirmer = ScriptedConfirmer(approve=True)
    registry.set_confirmer(confirmer)
    plugin = SpyPlugin("delete_everything", risk="dangerous")
    registry.register(plugin)

    result = await registry.execute(
        ToolCall(id="c5", name="delete_everything", arguments={"path": "/tmp/x"})
    )
    await asyncio.sleep(0.02)

    assert plugin.executed is True
    assert result.content == "did the thing"
    assert len(confirmer.asked) == 1
    assert confirmer.asked[0].risk == "dangerous"
    entry = _entries(tmp_path)[-1]
    assert entry["decision"] == "allowed" and entry["confirmed_by"] == "user"


async def test_confirmation_timeout_denies(bus: EventBus) -> None:
    registry = PluginRegistry(bus=bus, confirm_timeout_seconds=0.05)
    registry.set_confirmer(ScriptedConfirmer(hang=True))
    plugin = SpyPlugin("risky", risk="confirm")
    registry.register(plugin)

    result = await registry.execute(ToolCall(id="c6", name="risky", arguments={}))

    assert plugin.executed is False
    assert "not approved" in result.content


async def test_safe_action_skips_confirmation(bus: EventBus) -> None:
    registry = PluginRegistry(bus=bus)
    confirmer = ScriptedConfirmer(approve=False)  # would deny if consulted
    registry.set_confirmer(confirmer)
    plugin = SpyPlugin("calculator", risk="safe")
    registry.register(plugin)

    result = await registry.execute(ToolCall(id="c7", name="calculator", arguments={}))

    assert plugin.executed is True  # safe actions never prompt
    assert confirmer.asked == []
    assert result.content == "did the thing"
