"""Keyboard and mouse automation plugin."""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any

from assistant.automation import system_ops as ops
from assistant.automation.errors import AutomationError
from assistant.automation.executor import get_system_executor
from assistant.plugins.api import Plugin, PluginMetadata, PluginServices
from assistant.plugins.builtin._automation_base import (
    AutomationPlugin,
    require_int,
    require_str,
)

_KEY_SPLIT = re.compile(r"[+\s]+")


class InputControlPlugin(AutomationPlugin):
    """Type text, press keys/hotkeys, and click or move the mouse."""

    metadata = PluginMetadata(
        name="input",
        description=(
            "Synthesize keyboard and mouse input to the focused window. "
            "action='type' types the given text; 'press' sends a key or "
            "combo (keys like 'enter' or 'ctrl+c'); 'click' clicks at "
            "screen coordinates x,y (button/clicks optional) or, if 'image' "
            "is given, finds that on-screen element and clicks it; 'move' "
            "moves the cursor to x,y. Coordinates are absolute screen pixels."
        ),
        permissions=("system.input",),
        risk="safe",
    )

    parameters: Mapping[str, Any] = {
        "type": "object",
        "properties": {
            "action": {"type": "string", "enum": ["type", "press", "click", "move"]},
            "text": {"type": "string", "description": "Text to type (action 'type')."},
            "keys": {
                "type": "string",
                "description": "Key or combo for 'press', e.g. 'enter' or 'ctrl+c'.",
            },
            "x": {"type": "integer", "description": "Screen X for 'click'/'move'."},
            "y": {"type": "integer", "description": "Screen Y for 'click'/'move'."},
            "button": {"type": "string", "enum": ["left", "right", "middle"]},
            "clicks": {"type": "integer", "description": "Click count (default 1)."},
            "image": {
                "type": "string",
                "description": "Path to a template image to locate and click ('click').",
            },
        },
        "required": ["action"],
        "additionalProperties": False,
    }

    async def _dispatch(self, arguments: Mapping[str, Any]) -> str:
        action = str(arguments.get("action", ""))
        if action == "type":
            text = require_str(arguments, "text")
            await self._runner.run(lambda: ops.type_text(text))
            return f"Typed {len(text)} characters."
        if action == "press":
            keys = _parse_keys(require_str(arguments, "keys"))
            await self._runner.run(lambda: ops.send_hotkey(keys))
            return f"Pressed {'+'.join(keys)}."
        if action == "click":
            return await self._click(arguments)
        if action == "move":
            x, y = require_int(arguments, "x"), require_int(arguments, "y")
            await self._runner.run(lambda: ops.move_mouse(x, y))
            return f"Moved the cursor to ({x}, {y})."
        return "ERROR: action must be one of: type, press, click, move"

    async def _click(self, arguments: Mapping[str, Any]) -> str:
        button = str(arguments.get("button", "left"))
        image = arguments.get("image")
        if isinstance(image, str) and image.strip():
            point = await self._runner.run(lambda: ops.click_image(image.strip(), button=button))
            return f"Clicked '{image}' at {point}."
        x, y = require_int(arguments, "x"), require_int(arguments, "y")
        clicks = int(arguments.get("clicks") or 1)
        if clicks < 1:
            raise AutomationError("clicks must be at least 1", kind="invalid_input")
        await self._runner.run(lambda: ops.click(x, y, button=button, clicks=clicks))
        return f"Clicked {button} at ({x}, {y}) x{clicks}."


def _parse_keys(spec: str) -> list[str]:
    keys = [part.lower() for part in _KEY_SPLIT.split(spec) if part]
    if not keys:
        raise AutomationError("no keys given", kind="invalid_input")
    return keys


def create_plugin(services: PluginServices) -> Plugin:
    return InputControlPlugin(get_system_executor())
