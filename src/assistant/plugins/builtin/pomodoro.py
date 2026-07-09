"""Pomodoro plugin: work/break cycles that announce phases on the event bus."""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import Mapping
from typing import Any

from assistant.core.bus import EventBus
from assistant.core.errors import EventBusError
from assistant.plugins.api import Plugin, PluginMetadata, PluginServices
from assistant.plugins.builtin._tool_base import ToolPlugin
from assistant.plugins.events import PomodoroPhaseChanged


class PomodoroPlugin(ToolPlugin):
    metadata = PluginMetadata(
        name="pomodoro",
        description=(
            "Run a Pomodoro focus session. action='start' (optional work_minutes=25, "
            "break_minutes=5, cycles=4); 'stop' ends it; 'status' shows the current phase. "
            "Phase changes are announced to the user."
        ),
        permissions=(),
        risk="safe",
    )
    parameters: Mapping[str, Any] = {
        "type": "object",
        "properties": {
            "action": {"type": "string", "enum": ["start", "stop", "status"]},
            "work_minutes": {"type": "number"},
            "break_minutes": {"type": "number"},
            "cycles": {"type": "integer"},
        },
        "required": ["action"],
        "additionalProperties": False,
    }

    def __init__(self, bus: EventBus) -> None:
        self._bus = bus
        self._task: asyncio.Task[None] | None = None
        self._phase = "idle"
        self._cycle = 0

    async def _run(self, arguments: Mapping[str, Any]) -> str:
        action = str(arguments.get("action", ""))
        if action == "start":
            if self._task is not None and not self._task.done():
                return "A Pomodoro session is already running - stop it first."
            get = arguments.get
            work = float(arguments["work_minutes"]) if get("work_minutes") is not None else 25.0
            brk = float(arguments["break_minutes"]) if get("break_minutes") is not None else 5.0
            cycles = int(arguments["cycles"]) if get("cycles") is not None else 4
            if work <= 0 or brk <= 0 or cycles < 1:
                raise ValueError("work_minutes/break_minutes must be > 0 and cycles >= 1")
            self._phase, self._cycle = "work", 1  # visible to status before the task runs
            self._task = asyncio.ensure_future(self._session(work, brk, cycles))
            return f"Started Pomodoro: {cycles} x {work:g}m work / {brk:g}m break."
        if action == "stop":
            self._cancel()
            return "Pomodoro stopped."
        if action == "status":
            if self._task is None or self._task.done():
                return "No Pomodoro session running."
            return f"Pomodoro: {self._phase} (cycle {self._cycle})"
        return "ERROR: action must be start, stop, or status"

    async def _session(self, work: float, brk: float, cycles: int) -> None:
        try:
            for cycle in range(1, cycles + 1):
                await self._announce("work", cycle, cycles, work)
                await asyncio.sleep(work * 60)
                if cycle < cycles:
                    await self._announce("break", cycle, cycles, brk)
                    await asyncio.sleep(brk * 60)
            await self._announce("done", cycles, cycles, 0)
        except asyncio.CancelledError:
            raise

    async def _announce(self, phase: str, cycle: int, total: int, minutes: float) -> None:
        self._phase, self._cycle = phase, cycle
        with contextlib.suppress(EventBusError):
            await self._bus.publish(
                PomodoroPhaseChanged(phase=phase, cycle=cycle, total_cycles=total, minutes=minutes)
            )

    def _cancel(self) -> None:
        if self._task is not None:
            self._task.cancel()
            self._task = None
        self._phase, self._cycle = "idle", 0

    async def aclose(self) -> None:
        task = self._task
        self._cancel()
        if task is not None:
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await task


def create_plugin(services: PluginServices) -> Plugin:
    return PomodoroPlugin(services.bus)
