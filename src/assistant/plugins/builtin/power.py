"""Power control plugin: lock, sleep, restart, shutdown, cancel.

Every state-changing action confirms. Restart and shutdown are scheduled
with a cancellable countdown (Windows' native shutdown warning); 'cancel'
aborts a pending one and is itself safe (aborting is always allowed).
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from assistant.automation import power_ops as ops
from assistant.automation.executor import CommandRunner, get_system_executor
from assistant.plugins.api import Plugin, PluginMetadata, PluginServices, Risk
from assistant.plugins.builtin._automation_base import AutomationPlugin


class PowerPlugin(AutomationPlugin):
    """Lock, sleep, restart, shut down, or cancel a pending restart/shutdown."""

    metadata = PluginMetadata(
        name="power",
        description=(
            "Control the PC's power state. Actions: 'lock'; 'sleep'; "
            "'restart'; 'shutdown'; 'cancel' (abort a pending restart or "
            "shutdown). Restart and shutdown start a short, cancellable "
            "countdown before they fire. Every action except 'cancel' asks "
            "the user to confirm first."
        ),
        permissions=("system.power",),
        risk="dangerous",  # fail-closed default; risk_for narrows per action
    )

    parameters: Mapping[str, Any] = {
        "type": "object",
        "properties": {
            "action": {
                "type": "string",
                "enum": ["lock", "sleep", "restart", "shutdown", "cancel"],
            },
        },
        "required": ["action"],
        "additionalProperties": False,
    }

    def __init__(self, runner: CommandRunner, *, countdown_seconds: int) -> None:
        super().__init__(runner)
        self._countdown = countdown_seconds

    def risk_for(self, arguments: Mapping[str, Any]) -> Risk:
        action = str(arguments.get("action", ""))
        if action == "cancel":
            return "safe"  # aborting a shutdown is always allowed
        if action in ("lock", "sleep"):
            return "confirm"
        if action in ("restart", "shutdown"):
            return "dangerous"
        return "dangerous"

    async def _dispatch(self, arguments: Mapping[str, Any]) -> str:
        action = str(arguments.get("action", ""))
        message = "Atlas: scheduled by the assistant"
        if action == "lock":
            return await self._runner.run(ops.lock)
        if action == "sleep":
            return await self._runner.run(ops.sleep)
        if action == "restart":
            return await self._runner.run(
                lambda: ops.schedule_restart(self._countdown, message)
            )
        if action == "shutdown":
            return await self._runner.run(
                lambda: ops.schedule_shutdown(self._countdown, message)
            )
        if action == "cancel":
            return await self._runner.run(ops.cancel_pending)
        return "ERROR: action must be lock, sleep, restart, shutdown, or cancel"


def create_plugin(services: PluginServices) -> Plugin:
    return PowerPlugin(
        get_system_executor(),
        countdown_seconds=services.settings.automation.power.countdown_seconds,
    )
