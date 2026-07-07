"""Screenshot and screen-recording plugin (full screen or region)."""

from __future__ import annotations

import contextlib
from collections.abc import Mapping
from datetime import datetime
from pathlib import Path
from typing import Any

from assistant.automation import system_ops as ops
from assistant.automation.errors import AutomationError
from assistant.automation.executor import get_system_executor
from assistant.automation.recording import ScreenRecorder
from assistant.plugins.api import Plugin, PluginMetadata, PluginServices
from assistant.plugins.builtin._automation_base import AutomationPlugin, require_int


class ScreenCapturePlugin(AutomationPlugin):
    """Take screenshots and record the screen to files under ``data/``."""

    metadata = PluginMetadata(
        name="screen",
        description=(
            "Capture the screen. action='screenshot' saves a PNG (full "
            "screen, or a region if left/top/width/height are given); "
            "'record_start' begins a screen recording (optionally a region) "
            "and 'record_stop' finishes it and returns the file path. Only "
            "one recording runs at a time. Files are saved under the app's "
            "data directory."
        ),
        permissions=("system.screen",),
        risk="safe",
    )

    parameters: Mapping[str, Any] = {
        "type": "object",
        "properties": {
            "action": {
                "type": "string",
                "enum": ["screenshot", "record_start", "record_stop"],
            },
            "left": {"type": "integer", "description": "Region left (with top/width/height)."},
            "top": {"type": "integer", "description": "Region top."},
            "width": {"type": "integer", "description": "Region width."},
            "height": {"type": "integer", "description": "Region height."},
        },
        "required": ["action"],
        "additionalProperties": False,
    }

    def __init__(self, runner: Any, *, data_dir: Path) -> None:
        super().__init__(runner)
        self._screens = data_dir / "screenshots"
        self._recordings = data_dir / "recordings"
        self._recorder = ScreenRecorder()

    async def _dispatch(self, arguments: Mapping[str, Any]) -> str:
        action = str(arguments.get("action", ""))
        if action == "screenshot":
            region = _region(arguments)
            path = str(self._screens / f"screenshot-{_stamp()}.png")
            saved = await self._runner.run(lambda: ops.capture_screenshot(path, region))
            scope = "region" if region else "full screen"
            return f"Saved {scope} screenshot to {saved}."
        if action == "record_start":
            region = _region(arguments)
            path = str(self._recordings / f"recording-{_stamp()}.mp4")
            # Recorder manages its own capture thread; start is quick.
            await self._runner.run(lambda: self._recorder.start(path, region=region))
            return f"Recording started -> {path}. Call action='record_stop' to finish."
        if action == "record_stop":
            saved, seconds, frames = await self._runner.run(self._recorder.stop)
            return f"Recording saved to {saved} ({seconds:.1f}s, {frames} frames)."
        return "ERROR: action must be screenshot, record_start, or record_stop"

    async def aclose(self) -> None:
        # Never leave a dangling recording (and its writer) on shutdown.
        if self._recorder.recording:
            with contextlib.suppress(AutomationError):
                self._recorder.stop()


def _region(arguments: Mapping[str, Any]) -> tuple[int, int, int, int] | None:
    keys = ("left", "top", "width", "height")
    present = [key for key in keys if arguments.get(key) is not None]
    if not present:
        return None
    if len(present) != 4:
        raise AutomationError(
            "a region needs all of left, top, width, height", kind="invalid_input"
        )
    return (
        require_int(arguments, "left"),
        require_int(arguments, "top"),
        require_int(arguments, "width"),
        require_int(arguments, "height"),
    )


def _stamp() -> str:
    return datetime.now().strftime("%Y%m%d-%H%M%S")


def create_plugin(services: PluginServices) -> Plugin:
    return ScreenCapturePlugin(
        get_system_executor(), data_dir=services.settings.data_dir
    )
