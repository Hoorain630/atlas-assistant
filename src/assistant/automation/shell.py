"""Shell command execution with an allow-list policy.

Defense-in-depth for a genuinely dangerous capability:

- :func:`classify_command` decides whether a command may run *without* the
  explicit ``allow_unlisted`` opt-in: its base command must be on the
  allow-list AND it must contain no shell control operators (chaining,
  redirection, substitution). Anything else demands the override.
- :func:`run_shell` executes via ``cmd``/``powershell``. This is
  intentional shell execution - safety comes from the allow-list, the
  mandatory confirmation gate (the plugin is ``dangerous``), and logging
  the full command every time, not from avoiding a shell.
"""

from __future__ import annotations

import subprocess
from collections.abc import Sequence
from dataclasses import dataclass

from assistant.automation.errors import AutomationError

# Operators that chain, redirect, or expand - their presence forces the
# explicit opt-in even if the leading command is allow-listed.
_CONTROL_OPERATORS = ("&", "|", ";", ">", "<", "`", "$(", "&&", "||", "\n", "\r")


@dataclass(frozen=True)
class ShellClassification:
    base: str
    allowed_without_override: bool
    reason: str


@dataclass(frozen=True)
class ShellResult:
    return_code: int
    stdout: str
    stderr: str


def classify_command(command: str, allowlist: Sequence[str]) -> ShellClassification:
    """Decide whether *command* may run without ``allow_unlisted``."""
    stripped = command.strip()
    if not stripped:
        return ShellClassification("", False, "empty command")

    operator = next((op for op in _CONTROL_OPERATORS if op in stripped), None)
    first = stripped.split()[0]
    # Normalize: drop any path and a trailing .exe for the allow-list check.
    base = first.replace("/", "\\").split("\\")[-1].lower()
    if base.endswith(".exe"):
        base = base[:-4]

    allowed = {item.lower() for item in allowlist}
    if operator is not None:
        return ShellClassification(
            base, False, f"contains the shell operator {operator!r}"
        )
    if base not in allowed:
        return ShellClassification(base, False, f"'{base}' is not on the allow-list")
    return ShellClassification(base, True, "allow-listed")


def run_shell(command: str, *, kind: str = "cmd", timeout: float = 30.0) -> ShellResult:
    """Execute *command* through ``cmd`` or ``powershell`` and capture output."""
    if kind == "cmd":
        args = ["cmd", "/c", command]
    elif kind == "powershell":
        args = ["powershell", "-NoProfile", "-NonInteractive", "-Command", command]
    else:
        raise AutomationError(
            f"unknown shell '{kind}' (use cmd or powershell)", kind="invalid_input"
        )

    try:
        completed = subprocess.run(
            args, capture_output=True, text=True, timeout=timeout
        )
    except subprocess.TimeoutExpired as exc:
        raise AutomationError(
            f"command timed out after {timeout:g}s", kind="backend_error"
        ) from exc
    except FileNotFoundError as exc:
        raise AutomationError(
            f"'{kind}' is unavailable (not Windows?)", kind="unsupported"
        ) from exc
    except OSError as exc:
        raise AutomationError(f"could not run the command: {exc}") from exc
    return ShellResult(
        return_code=completed.returncode,
        stdout=completed.stdout or "",
        stderr=completed.stderr or "",
    )
