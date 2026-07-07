"""Power actions for the power plugin.

Lock and sleep are immediate. Restart and shutdown are *scheduled* with
Windows' native, cancellable countdown (``shutdown /t N``, which shows the
OS shutdown warning); :func:`cancel_pending` aborts it (``shutdown /a``).
All argument vectors are fixed (no shell).
"""

from __future__ import annotations

import subprocess

from assistant.automation.errors import AutomationError

_TIMEOUT = 10.0
_MESSAGE_MAX = 200


def _run(args: list[str], action: str) -> None:
    try:
        completed = subprocess.run(args, capture_output=True, text=True, timeout=_TIMEOUT)
    except FileNotFoundError as exc:
        raise AutomationError(
            f"{action} is unavailable (not Windows?)", kind="unsupported"
        ) from exc
    except OSError as exc:
        raise AutomationError(f"could not {action}: {exc}") from exc
    if completed.returncode != 0:
        detail = (completed.stderr or completed.stdout).strip() or completed.returncode
        raise AutomationError(f"could not {action}: {detail}")


def lock() -> str:
    _run(["rundll32.exe", "user32.dll,LockWorkStation"], "lock the PC")
    return "locked the PC"


def sleep() -> str:
    # bHibernate=0 -> sleep (not hibernate); bForce=1; bWakeupEventsDisabled=0
    _run(["rundll32.exe", "powrprof.dll,SetSuspendState", "0,1,0"], "sleep")
    return "putting the PC to sleep"


def schedule_restart(delay_seconds: int, message: str) -> str:
    _schedule("/r", delay_seconds, message, "restart")
    return f"restarting in {delay_seconds}s - use action='cancel' to abort"


def schedule_shutdown(delay_seconds: int, message: str) -> str:
    _schedule("/s", delay_seconds, message, "shut down")
    return f"shutting down in {delay_seconds}s - use action='cancel' to abort"


def cancel_pending() -> str:
    try:
        completed = subprocess.run(
            ["shutdown", "/a"], capture_output=True, text=True, timeout=_TIMEOUT
        )
    except OSError as exc:
        raise AutomationError(f"could not cancel: {exc}") from exc
    if completed.returncode != 0:
        # /a returns non-zero when nothing is scheduled.
        raise AutomationError("no restart or shutdown is scheduled to cancel", kind="not_found")
    return "cancelled the pending restart/shutdown"


def _schedule(flag: str, delay_seconds: int, message: str, action: str) -> None:
    if delay_seconds < 0:
        raise AutomationError("delay must not be negative", kind="invalid_input")
    safe_message = message.replace("\r", " ").replace("\n", " ")[:_MESSAGE_MAX]
    _run(
        ["shutdown", flag, "/t", str(delay_seconds), "/c", safe_message],
        action,
    )
