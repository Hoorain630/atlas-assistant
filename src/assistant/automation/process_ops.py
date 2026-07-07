"""Process management for the processes plugin.

Listing and killing go through the Windows ``tasklist``/``taskkill``
utilities with fixed argument vectors (no shell, so process names can't
inject). Focus reuses the pywin32 window helpers on the STA thread.
"""

from __future__ import annotations

import csv
import io
import subprocess
from dataclasses import dataclass

from assistant.automation.errors import AutomationError
from assistant.automation.system_ops import _visible_windows, _win32

_TIMEOUT = 15.0
_WILDCARDS = frozenset("*?")


@dataclass(frozen=True)
class ProcessInfo:
    name: str
    pid: int
    memory: str


def list_processes(*, name_filter: str | None = None, limit: int = 50) -> list[ProcessInfo]:
    """Running processes (name, pid, memory), optionally filtered by name substring."""
    try:
        completed = subprocess.run(
            ["tasklist", "/fo", "csv", "/nh"],
            capture_output=True,
            text=True,
            timeout=_TIMEOUT,
        )
    except FileNotFoundError as exc:
        raise AutomationError("tasklist is unavailable (not Windows?)", kind="unsupported") from exc
    except OSError as exc:
        raise AutomationError(f"could not list processes: {exc}") from exc
    if completed.returncode != 0:
        raise AutomationError(f"tasklist failed: {completed.stderr.strip()}")

    needle = name_filter.lower() if name_filter else None
    processes: list[ProcessInfo] = []
    for row in csv.reader(io.StringIO(completed.stdout)):
        if len(row) < 5:
            continue
        name, pid_text, _session, _num, memory = row[0], row[1], row[2], row[3], row[4]
        if needle and needle not in name.lower():
            continue
        try:
            pid = int(pid_text)
        except ValueError:
            continue
        processes.append(ProcessInfo(name=name, pid=pid, memory=memory))
        if len(processes) >= limit:
            break
    return processes


def focus_process(name: str) -> str:
    """Bring a visible window belonging to a process named like *name* to the front."""
    win32gui, win32con, win32process = _win32()
    by_pid = {info.pid: info.name for info in list_processes(limit=1000)}
    needle = name.lower()
    for hwnd, title in _visible_windows(win32gui):
        _thread_id, pid = win32process.GetWindowThreadProcessId(hwnd)
        image = by_pid.get(pid, "")
        if needle in image.lower():
            try:
                win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
                win32gui.SetForegroundWindow(hwnd)
            except Exception as exc:
                raise AutomationError(
                    f"the OS refused to focus '{image}': {exc}", kind="permission_denied"
                ) from exc
            return f"{image} - {title}"
    raise AutomationError(f"no window found for a process named '{name}'", kind="not_found")


def kill_process(target: str) -> str:
    """Force-terminate a process by PID (all digits) or image name."""
    target = target.strip()
    if not target:
        raise AutomationError("no process given", kind="invalid_input")
    if _WILDCARDS & set(target):
        raise AutomationError(
            "wildcards are not allowed when killing a process", kind="invalid_input"
        )

    if target.isdigit():
        args = ["taskkill", "/F", "/PID", target]
        label = f"PID {target}"
    else:
        image = target if target.lower().endswith(".exe") else f"{target}.exe"
        args = ["taskkill", "/F", "/IM", image]
        label = image

    try:
        completed = subprocess.run(args, capture_output=True, text=True, timeout=_TIMEOUT)
    except OSError as exc:
        raise AutomationError(f"could not kill {label}: {exc}") from exc
    if completed.returncode != 0:
        message = (completed.stderr or completed.stdout).strip().lower()
        if "not found" in message or "no running" in message or "could not find" in message:
            raise AutomationError(f"no running process for {label}", kind="not_found")
        if "access is denied" in message or "denied" in message:
            raise AutomationError(f"access denied killing {label}", kind="permission_denied")
        raise AutomationError(f"could not kill {label}: {message or completed.returncode}")
    return f"killed {label}"
