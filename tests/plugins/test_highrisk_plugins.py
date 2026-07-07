"""High-risk plugin logic (formatting, action mapping, validation).

Confirmation gating is proved in test_confirmation_gating.py; here the
plugins run directly with an InlineRunner and mocked ops.
"""

from __future__ import annotations

import pytest
from conftest import InlineRunner

from assistant.automation import file_ops, power_ops, process_ops
from assistant.automation import shell as shell_ops
from assistant.automation.errors import AutomationError
from assistant.plugins.builtin.file_ops import FileOpsPlugin
from assistant.plugins.builtin.power import PowerPlugin
from assistant.plugins.builtin.process_control import ProcessControlPlugin
from assistant.plugins.builtin.shell import ShellPlugin


@pytest.fixture
def runner() -> InlineRunner:
    return InlineRunner()


# -- shell formatting ---------------------------------------------------------


async def test_shell_formats_output(
    runner: InlineRunner, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        shell_ops,
        "run_shell",
        lambda command, kind="cmd", timeout=30.0: shell_ops.ShellResult(0, "hello\n", ""),
    )
    plugin = ShellPlugin(runner, allowlist=("echo",), timeout_seconds=30.0)
    result = await plugin.execute({"command": "echo hello"})
    assert "exit code: 0" in result
    assert "hello" in result


async def test_shell_reports_stderr_and_exit_code(
    runner: InlineRunner, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        shell_ops,
        "run_shell",
        lambda command, kind="cmd", timeout=30.0: shell_ops.ShellResult(1, "", "bad thing"),
    )
    plugin = ShellPlugin(runner, allowlist=("git",), timeout_seconds=30.0)
    result = await plugin.execute({"command": "git nope"})
    assert "exit code: 1" in result and "bad thing" in result


async def test_shell_missing_command_is_error(runner: InlineRunner) -> None:
    plugin = ShellPlugin(runner, allowlist=("dir",), timeout_seconds=30.0)
    result = await plugin.execute({"command": "  "})
    assert result.startswith("ERROR:")


# -- process formatting -------------------------------------------------------


async def test_process_list_formats_rows(
    runner: InlineRunner, monkeypatch: pytest.MonkeyPatch
) -> None:
    procs = [
        process_ops.ProcessInfo(name="notepad.exe", pid=111, memory="10 MB"),
        process_ops.ProcessInfo(name="chrome.exe", pid=222, memory="500 MB"),
    ]
    monkeypatch.setattr(process_ops, "list_processes", lambda name_filter=None: procs)
    result = await ProcessControlPlugin(runner).execute({"action": "list"})
    assert "notepad.exe (pid 111, 10 MB)" in result
    assert "chrome.exe (pid 222, 500 MB)" in result


async def test_process_kill_missing_target_is_error(runner: InlineRunner) -> None:
    result = await ProcessControlPlugin(runner).execute({"action": "kill"})
    assert result.startswith("ERROR:") and "target" in result


# -- power action mapping -----------------------------------------------------


async def test_power_restart_uses_configured_countdown(
    runner: InlineRunner, monkeypatch: pytest.MonkeyPatch
) -> None:
    captured: dict[str, int] = {}
    monkeypatch.setattr(
        power_ops,
        "schedule_restart",
        lambda delay, msg: captured.setdefault("delay", delay) or "restarting",
    )
    plugin = PowerPlugin(runner, countdown_seconds=15)
    await plugin.execute({"action": "restart"})
    assert captured["delay"] == 15


async def test_power_lock_and_sleep_map_to_ops(
    runner: InlineRunner, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[str] = []
    monkeypatch.setattr(power_ops, "lock", lambda: calls.append("lock") or "locked")
    monkeypatch.setattr(power_ops, "sleep", lambda: calls.append("sleep") or "sleeping")
    plugin = PowerPlugin(runner, countdown_seconds=30)
    await plugin.execute({"action": "lock"})
    await plugin.execute({"action": "sleep"})
    assert calls == ["lock", "sleep"]


# -- file search formatting ---------------------------------------------------


async def test_file_search_formats_and_caps(
    runner: InlineRunner, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(file_ops, "search_files", lambda root, pattern, max_results: ["a", "b"])
    plugin = FileOpsPlugin(runner, search_max_results=2)
    result = await plugin.execute({"action": "search", "root": ".", "pattern": "*"})
    assert "Found 2 match(es) (capped)" in result


async def test_file_delete_missing_path_is_error(runner: InlineRunner) -> None:
    plugin = FileOpsPlugin(runner, search_max_results=10)
    result = await plugin.execute({"action": "delete"})
    assert result.startswith("ERROR:") and "path" in result


async def test_file_error_maps_to_error_string(
    runner: InlineRunner, monkeypatch: pytest.MonkeyPatch
) -> None:
    def boom(path: str, recursive: bool = False) -> str:
        raise AutomationError("path not found: x", kind="not_found")

    monkeypatch.setattr(file_ops, "delete_path", boom)
    plugin = FileOpsPlugin(runner, search_max_results=10)
    result = await plugin.execute({"action": "delete", "path": "x"})
    assert result.startswith("ERROR:") and "not_found" in result
