"""Process management plugin: list, focus, kill.

Mixed risk: ``list`` and ``focus`` are safe; ``kill`` always confirms.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from assistant.automation import process_ops as ops
from assistant.automation.executor import get_system_executor
from assistant.plugins.api import Plugin, PluginMetadata, PluginServices, Risk
from assistant.plugins.builtin._automation_base import AutomationPlugin, require_str


class ProcessControlPlugin(AutomationPlugin):
    """Inspect and control running processes."""

    metadata = PluginMetadata(
        name="processes",
        description=(
            "Manage running processes. action='list' shows running "
            "processes (optionally filtered by 'name'); 'focus' brings a "
            "process's window to the front by 'name'; 'kill' force-"
            "terminates a process by 'target' (a PID or image name) and "
            "always asks the user to confirm first."
        ),
        permissions=("system.process",),
        risk="dangerous",  # fail-closed default; risk_for narrows per action
    )

    parameters: Mapping[str, Any] = {
        "type": "object",
        "properties": {
            "action": {"type": "string", "enum": ["list", "focus", "kill"]},
            "name": {"type": "string", "description": "Name filter ('list') or target ('focus')."},
            "target": {"type": "string", "description": "PID or image name ('kill')."},
        },
        "required": ["action"],
        "additionalProperties": False,
    }

    def risk_for(self, arguments: Mapping[str, Any]) -> Risk:
        action = str(arguments.get("action", ""))
        if action in ("list", "focus"):
            return "safe"
        if action == "kill":
            return "dangerous"
        return "dangerous"

    async def _dispatch(self, arguments: Mapping[str, Any]) -> str:
        action = str(arguments.get("action", ""))
        if action == "list":
            name = arguments.get("name")
            name_filter = str(name) if isinstance(name, str) and name.strip() else None
            processes = await self._runner.run(
                lambda: ops.list_processes(name_filter=name_filter)
            )
            if not processes:
                return "No matching processes."
            rows = "\n".join(f"- {p.name} (pid {p.pid}, {p.memory})" for p in processes)
            return f"{len(processes)} process(es):\n{rows}"
        if action == "focus":
            name = require_str(arguments, "name")
            matched = await self._runner.run(lambda: ops.focus_process(name))
            return f"Focused {matched}."
        if action == "kill":
            target = require_str(arguments, "target")
            return await self._runner.run(lambda: ops.kill_process(target))
        return "ERROR: action must be list, focus, or kill"


def create_plugin(services: PluginServices) -> Plugin:
    return ProcessControlPlugin(get_system_executor())
