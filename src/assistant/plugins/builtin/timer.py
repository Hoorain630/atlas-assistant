"""Timer plugin: named countdowns that announce themselves on the event bus.

When a timer elapses, a :class:`TimerFired` event is published; the chat
REPL subscribes and prints a notification. Pending timers are cancelled on
shutdown via ``aclose``.
"""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import Mapping
from typing import Any

from assistant.core.bus import EventBus
from assistant.core.errors import EventBusError
from assistant.plugins.api import Plugin, PluginMetadata, PluginServices
from assistant.plugins.events import TimerFired

_MAX_SECONDS = 86_400.0  # one day


class TimerPlugin:
    """Set, list, and cancel countdown timers."""

    metadata = PluginMetadata(
        name="timer",
        description=(
            "Manage countdown timers for the user. Call with action='set' "
            "and seconds (optionally a label) when the user asks for a "
            "timer or reminder in relative time; 'list' shows pending "
            "timers; 'cancel' stops one by label. The user is notified "
            "automatically when a timer fires."
        ),
        permissions=(),
        risk="safe",
    )

    parameters: Mapping[str, Any] = {
        "type": "object",
        "properties": {
            "action": {
                "type": "string",
                "enum": ["set", "list", "cancel"],
                "description": "What to do.",
            },
            "seconds": {
                "type": "number",
                "description": "Countdown length in seconds (action='set').",
            },
            "label": {
                "type": "string",
                "description": "Timer name; auto-generated for 'set' if omitted.",
            },
        },
        "required": ["action"],
        "additionalProperties": False,
    }

    def __init__(self, bus: EventBus) -> None:
        self._bus = bus
        self._timers: dict[str, tuple[asyncio.Task[None], float]] = {}
        self._sequence = 0

    async def execute(self, arguments: Mapping[str, Any]) -> str:
        action = str(arguments.get("action", ""))
        if action == "set":
            return self._set(arguments)
        if action == "list":
            return self._list()
        if action == "cancel":
            return self._cancel(str(arguments.get("label", "")).strip())
        return "ERROR: action must be one of: set, list, cancel"

    async def aclose(self) -> None:
        timers, self._timers = dict(self._timers), {}
        for task, _ in timers.values():
            task.cancel()
        for task, _ in timers.values():
            with contextlib.suppress(asyncio.CancelledError):
                await task

    def _set(self, arguments: Mapping[str, Any]) -> str:
        raw_seconds = arguments.get("seconds")
        try:
            seconds = float(raw_seconds)  # type: ignore[arg-type]
        except (TypeError, ValueError):
            return "ERROR: 'seconds' is required for action='set' and must be a number"
        if not 0 < seconds <= _MAX_SECONDS:
            return f"ERROR: seconds must be between 0 and {int(_MAX_SECONDS)}"

        label = str(arguments.get("label", "")).strip()
        if not label:
            self._sequence += 1
            label = f"timer-{self._sequence}"
        if label in self._timers:
            return f"ERROR: a timer labeled '{label}' already exists"

        loop = asyncio.get_running_loop()
        task = loop.create_task(self._run(label, seconds), name=f"timer:{label}")
        self._timers[label] = (task, loop.time() + seconds)
        return f"Timer '{label}' set for {seconds:g} seconds."

    def _list(self) -> str:
        if not self._timers:
            return "No timers pending."
        loop = asyncio.get_running_loop()
        lines = [
            f"- '{label}': {max(0.0, deadline - loop.time()):.0f}s remaining"
            for label, (_, deadline) in sorted(self._timers.items())
        ]
        return "Pending timers:\n" + "\n".join(lines)

    def _cancel(self, label: str) -> str:
        if not label:
            return "ERROR: 'label' is required for action='cancel'"
        entry = self._timers.pop(label, None)
        if entry is None:
            return f"ERROR: no timer labeled '{label}'"
        entry[0].cancel()
        return f"Timer '{label}' cancelled."

    async def _run(self, label: str, seconds: float) -> None:
        await asyncio.sleep(seconds)
        self._timers.pop(label, None)
        # Suppressed: the bus may already be closed during shutdown.
        with contextlib.suppress(EventBusError):
            await self._bus.publish(TimerFired(label=label, seconds=seconds))


def create_plugin(services: PluginServices) -> Plugin:
    return TimerPlugin(services.bus)
