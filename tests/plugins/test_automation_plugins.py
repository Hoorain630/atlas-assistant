"""Automation plugin tests: every OS call is mocked at the facade boundary."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from conftest import InlineRunner  # tests/plugins/conftest.py (dir on sys.path)

from assistant.automation import system_ops as ops
from assistant.automation.errors import AutomationError
from assistant.plugins.builtin.app_control import AppControlPlugin
from assistant.plugins.builtin.clipboard import ClipboardPlugin
from assistant.plugins.builtin.input_control import InputControlPlugin
from assistant.plugins.builtin.media_control import MediaControlPlugin
from assistant.plugins.builtin.notify import NotifyPlugin
from assistant.plugins.builtin.screen_capture import ScreenCapturePlugin
from assistant.plugins.builtin.web import WebPlugin
from assistant.plugins.builtin.window_control import WindowControlPlugin

# -- apps ---------------------------------------------------------------------


async def test_app_open_launches(monkeypatch: pytest.MonkeyPatch, runner: InlineRunner) -> None:
    monkeypatch.setattr(ops, "launch_app", lambda name: f"launched '{name}'")
    plugin = AppControlPlugin(runner)
    assert await plugin.execute({"action": "open", "name": "notepad"}) == "launched 'notepad'"


async def test_app_open_not_found_maps_to_error(
    monkeypatch: pytest.MonkeyPatch, runner: InlineRunner
) -> None:
    def boom(name: str) -> str:
        raise AutomationError(f"application '{name}' was not found", kind="not_found")

    monkeypatch.setattr(ops, "launch_app", boom)
    result = await AppControlPlugin(runner).execute({"action": "open", "name": "ghost"})
    assert result.startswith("ERROR:")
    assert "not_found" in result


async def test_app_close_reports_count(
    monkeypatch: pytest.MonkeyPatch, runner: InlineRunner
) -> None:
    monkeypatch.setattr(ops, "close_app", lambda query: 2)
    result = await AppControlPlugin(runner).execute({"action": "close", "name": "notepad"})
    assert "Closed 2 window(s)" in result


async def test_app_missing_name_is_error(runner: InlineRunner) -> None:
    result = await AppControlPlugin(runner).execute({"action": "open"})
    assert result.startswith("ERROR:") and "name" in result


# -- windows ------------------------------------------------------------------


async def test_windows_list(monkeypatch: pytest.MonkeyPatch, runner: InlineRunner) -> None:
    monkeypatch.setattr(ops, "list_windows", lambda: ["Untitled - Notepad", "Calculator"])
    result = await WindowControlPlugin(runner).execute({"action": "list"})
    assert "Untitled - Notepad" in result and "Calculator" in result


async def test_windows_list_empty(monkeypatch: pytest.MonkeyPatch, runner: InlineRunner) -> None:
    monkeypatch.setattr(ops, "list_windows", list)
    assert await WindowControlPlugin(runner).execute({"action": "list"}) == "No visible windows."


async def test_windows_focus(monkeypatch: pytest.MonkeyPatch, runner: InlineRunner) -> None:
    monkeypatch.setattr(ops, "focus_window", lambda q: "Untitled - Notepad")
    result = await WindowControlPlugin(runner).execute({"action": "focus", "title": "notepad"})
    assert result == "Focused 'Untitled - Notepad'."


async def test_windows_maximize(monkeypatch: pytest.MonkeyPatch, runner: InlineRunner) -> None:
    seen: dict[str, str] = {}

    def fake(query: str, state: str) -> str:
        seen["state"] = state
        return "Calculator"

    monkeypatch.setattr(ops, "set_window_state", fake)
    result = await WindowControlPlugin(runner).execute({"action": "maximize", "title": "calc"})
    assert seen["state"] == "maximize"
    assert result == "Maximized 'Calculator'."


async def test_windows_focus_not_found(
    monkeypatch: pytest.MonkeyPatch, runner: InlineRunner
) -> None:
    def boom(query: str) -> str:
        raise AutomationError("no open window matches 'ghost'", kind="not_found")

    monkeypatch.setattr(ops, "focus_window", boom)
    result = await WindowControlPlugin(runner).execute({"action": "focus", "title": "ghost"})
    assert result.startswith("ERROR:") and "not_found" in result


# -- input --------------------------------------------------------------------


async def test_input_type(monkeypatch: pytest.MonkeyPatch, runner: InlineRunner) -> None:
    typed: list[str] = []
    monkeypatch.setattr(ops, "type_text", lambda text: typed.append(text))
    result = await InputControlPlugin(runner).execute({"action": "type", "text": "hello"})
    assert typed == ["hello"]
    assert "Typed 5 characters" in result


async def test_input_press_parses_combo(
    monkeypatch: pytest.MonkeyPatch, runner: InlineRunner
) -> None:
    pressed: list[list[str]] = []
    monkeypatch.setattr(ops, "send_hotkey", lambda keys: pressed.append(keys))
    result = await InputControlPlugin(runner).execute({"action": "press", "keys": "ctrl+c"})
    assert pressed == [["ctrl", "c"]]
    assert "ctrl+c" in result


async def test_input_click_coordinates(
    monkeypatch: pytest.MonkeyPatch, runner: InlineRunner
) -> None:
    recorded: list[tuple[Any, ...]] = []
    monkeypatch.setattr(
        ops,
        "click",
        lambda x, y, button="left", clicks=1: recorded.append((x, y, button, clicks)),
    )
    result = await InputControlPlugin(runner).execute(
        {"action": "click", "x": 100, "y": 200, "button": "right"}
    )
    assert recorded == [(100, 200, "right", 1)]
    assert "Clicked right at (100, 200)" in result


async def test_input_click_on_detected_image(
    monkeypatch: pytest.MonkeyPatch, runner: InlineRunner
) -> None:
    monkeypatch.setattr(ops, "click_image", lambda image, button="left": (42, 24))
    result = await InputControlPlugin(runner).execute(
        {"action": "click", "image": "button.png"}
    )
    assert "Clicked 'button.png' at (42, 24)" in result


async def test_input_click_missing_coordinates_is_error(runner: InlineRunner) -> None:
    result = await InputControlPlugin(runner).execute({"action": "click"})
    assert result.startswith("ERROR:")


# -- clipboard ----------------------------------------------------------------


async def test_clipboard_get(monkeypatch: pytest.MonkeyPatch, runner: InlineRunner) -> None:
    monkeypatch.setattr(ops, "get_clipboard", lambda: "copied text")
    result = await ClipboardPlugin(runner).execute({"action": "get"})
    assert "copied text" in result


async def test_clipboard_set(monkeypatch: pytest.MonkeyPatch, runner: InlineRunner) -> None:
    written: list[str] = []
    monkeypatch.setattr(ops, "set_clipboard", lambda text: written.append(text))
    result = await ClipboardPlugin(runner).execute({"action": "set", "text": "remember"})
    assert written == ["remember"]
    assert "Copied 8 characters" in result


# -- media --------------------------------------------------------------------


async def test_volume_get(monkeypatch: pytest.MonkeyPatch, runner: InlineRunner) -> None:
    monkeypatch.setattr(ops, "get_volume", lambda: 42)
    assert "42%" in await MediaControlPlugin(runner).execute({"action": "volume_get"})


async def test_volume_set(monkeypatch: pytest.MonkeyPatch, runner: InlineRunner) -> None:
    levels: list[int] = []
    monkeypatch.setattr(ops, "set_volume", lambda level: levels.append(level))
    result = await MediaControlPlugin(runner).execute({"action": "volume_set", "level": 30})
    assert levels == [30] and "30%" in result


async def test_brightness_set_out_of_range_maps_to_error(
    monkeypatch: pytest.MonkeyPatch, runner: InlineRunner
) -> None:
    def boom(level: int) -> None:
        raise AutomationError("brightness must be between 0 and 100", kind="invalid_input")

    monkeypatch.setattr(ops, "set_brightness", boom)
    result = await MediaControlPlugin(runner).execute({"action": "brightness_set", "level": 500})
    assert result.startswith("ERROR:") and "invalid_input" in result


async def test_mute_and_unmute(monkeypatch: pytest.MonkeyPatch, runner: InlineRunner) -> None:
    calls: list[bool] = []
    monkeypatch.setattr(ops, "set_mute", lambda muted: calls.append(muted))
    assert await MediaControlPlugin(runner).execute({"action": "mute"}) == "Muted."
    assert await MediaControlPlugin(runner).execute({"action": "unmute"}) == "Unmuted."
    assert calls == [True, False]


# -- notify -------------------------------------------------------------------


async def test_notify(monkeypatch: pytest.MonkeyPatch, runner: InlineRunner) -> None:
    shown: list[tuple[str, str]] = []
    monkeypatch.setattr(ops, "show_notification", lambda t, m: shown.append((t, m)))
    result = await NotifyPlugin(runner).execute({"title": "Done", "message": "Build finished"})
    assert shown == [("Done", "Build finished")]
    assert "Done" in result


async def test_notify_backend_missing_maps_to_error(
    monkeypatch: pytest.MonkeyPatch, runner: InlineRunner
) -> None:
    def boom(title: str, message: str) -> None:
        raise AutomationError("the 'windows-toasts' backend is missing", kind="backend_missing")

    monkeypatch.setattr(ops, "show_notification", boom)
    result = await NotifyPlugin(runner).execute({"title": "x", "message": "y"})
    assert result.startswith("ERROR:") and "backend_missing" in result


# -- web ----------------------------------------------------------------------


async def test_open_url(monkeypatch: pytest.MonkeyPatch, runner: InlineRunner) -> None:
    opened: list[str] = []
    monkeypatch.setattr(ops, "open_url", lambda url: opened.append(url))
    result = await WebPlugin(runner).execute({"url": "https://example.com"})
    assert opened == ["https://example.com"]
    assert "example.com" in result


async def test_open_url_rejects_bad_scheme(
    monkeypatch: pytest.MonkeyPatch, runner: InlineRunner
) -> None:
    def boom(url: str) -> None:
        raise AutomationError("only http(s) URLs may be opened", kind="invalid_input")

    monkeypatch.setattr(ops, "open_url", boom)
    result = await WebPlugin(runner).execute({"url": "file:///etc/passwd"})
    assert result.startswith("ERROR:") and "invalid_input" in result


# -- screen -------------------------------------------------------------------


async def test_screenshot_full_screen(
    monkeypatch: pytest.MonkeyPatch, runner: InlineRunner, tmp_path: Path
) -> None:
    captured: list[tuple[str, Any]] = []

    def fake(path: str, region: Any) -> str:
        captured.append((path, region))
        return path

    monkeypatch.setattr(ops, "capture_screenshot", fake)
    plugin = ScreenCapturePlugin(runner, data_dir=tmp_path)
    result = await plugin.execute({"action": "screenshot"})
    assert captured[0][1] is None  # full screen
    assert "full screen screenshot" in result
    assert str(tmp_path / "screenshots") in result


async def test_screenshot_region(
    monkeypatch: pytest.MonkeyPatch, runner: InlineRunner, tmp_path: Path
) -> None:
    captured: list[tuple[str, Any]] = []
    monkeypatch.setattr(
        ops, "capture_screenshot", lambda path, region: captured.append((path, region)) or path
    )
    plugin = ScreenCapturePlugin(runner, data_dir=tmp_path)
    result = await plugin.execute(
        {"action": "screenshot", "left": 0, "top": 0, "width": 800, "height": 600}
    )
    assert captured[0][1] == (0, 0, 800, 600)
    assert "region screenshot" in result


async def test_screenshot_partial_region_is_error(
    runner: InlineRunner, tmp_path: Path
) -> None:
    plugin = ScreenCapturePlugin(runner, data_dir=tmp_path)
    result = await plugin.execute({"action": "screenshot", "left": 0, "top": 0})
    assert result.startswith("ERROR:") and "region needs all" in result


async def test_recording_start_and_stop(runner: InlineRunner, tmp_path: Path) -> None:
    plugin = ScreenCapturePlugin(runner, data_dir=tmp_path)

    class FakeRecorder:
        def __init__(self) -> None:
            self.started: str | None = None
            self.recording = False

        def start(self, path: str, *, region: Any = None) -> None:
            self.started = path
            self.recording = True

        def stop(self) -> tuple[str, float, int]:
            self.recording = False
            assert self.started is not None
            return self.started, 1.5, 18

    plugin._recorder = FakeRecorder()  # type: ignore[assignment]

    started = await plugin.execute({"action": "record_start"})
    assert "Recording started" in started
    assert str(tmp_path / "recordings") in started

    stopped = await plugin.execute({"action": "record_stop"})
    assert "1.5s, 18 frames" in stopped
