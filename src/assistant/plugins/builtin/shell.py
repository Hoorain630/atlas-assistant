"""Shell execution plugin: allow-listed cmd/PowerShell, opt-in override.

Always ``dangerous`` (every command confirms). Beyond the confirmation
gate: a command runs only if its base is allow-listed and it has no shell
control operators, unless the caller explicitly sets ``allow_unlisted``.
The full command is logged on every attempt - store secrets elsewhere, not
in shell arguments.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from loguru import logger

from assistant.automation import shell as ops
from assistant.automation.executor import CommandRunner, get_system_executor
from assistant.plugins.api import Plugin, PluginMetadata, PluginServices, Risk
from assistant.plugins.builtin._automation_base import AutomationPlugin, require_str

_OUTPUT_MAX = 4000


class ShellPlugin(AutomationPlugin):
    """Run a cmd or PowerShell command under an allow-list policy."""

    metadata = PluginMetadata(
        name="shell",
        description=(
            "Run a Windows command via cmd (default) or PowerShell and "
            "return its output. Provide 'command'; optionally shell='cmd' "
            "or 'powershell'. Commands are allow-listed - to run something "
            "not on the list, or that chains/redirects, set "
            "allow_unlisted=true to explicitly override. Every command is "
            "confirmed by the user and logged in full."
        ),
        permissions=("system.shell",),
        risk="dangerous",
    )

    parameters: Mapping[str, Any] = {
        "type": "object",
        "properties": {
            "command": {"type": "string", "description": "The command line to run."},
            "shell": {"type": "string", "enum": ["cmd", "powershell"]},
            "allow_unlisted": {
                "type": "boolean",
                "description": "Explicitly permit a non-allow-listed or chained command.",
            },
        },
        "required": ["command"],
        "additionalProperties": False,
    }

    def risk_for(self, arguments: Mapping[str, Any]) -> Risk:
        return "dangerous"  # every shell command confirms

    def __init__(
        self, runner: CommandRunner, *, allowlist: Sequence[str], timeout_seconds: float
    ) -> None:
        super().__init__(runner)
        self._allowlist = tuple(allowlist)
        self._timeout = timeout_seconds

    async def _dispatch(self, arguments: Mapping[str, Any]) -> str:
        command = require_str(arguments, "command")
        shell = str(arguments.get("shell") or "cmd")
        allow_unlisted = bool(arguments.get("allow_unlisted", False))

        classification = ops.classify_command(command, self._allowlist)
        # Log the full command on every attempt, before deciding to run.
        logger.info(
            "shell command requested (shell={}, allow_unlisted={}, {}): {}",
            shell,
            allow_unlisted,
            classification.reason,
            command,
        )

        if not classification.allowed_without_override and not allow_unlisted:
            return (
                f"ERROR: refusing to run this command - {classification.reason}. "
                "Set allow_unlisted=true to override explicitly."
            )

        result = await self._runner.run(
            lambda: ops.run_shell(command, kind=shell, timeout=self._timeout)
        )
        return _format(result)


def _format(result: ops.ShellResult) -> str:
    parts = [f"exit code: {result.return_code}"]
    if result.stdout.strip():
        parts.append("stdout:\n" + _clip(result.stdout))
    if result.stderr.strip():
        parts.append("stderr:\n" + _clip(result.stderr))
    if not result.stdout.strip() and not result.stderr.strip():
        parts.append("(no output)")
    return "\n".join(parts)


def _clip(text: str) -> str:
    text = text.strip()
    return text[:_OUTPUT_MAX] + ("\n... (truncated)" if len(text) > _OUTPUT_MAX else "")


def create_plugin(services: PluginServices) -> Plugin:
    shell_settings = services.settings.automation.shell
    return ShellPlugin(
        get_system_executor(),
        allowlist=shell_settings.allowlist,
        timeout_seconds=shell_settings.timeout_seconds,
    )
