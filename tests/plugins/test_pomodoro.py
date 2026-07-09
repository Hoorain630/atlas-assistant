"""Pomodoro plugin."""

from __future__ import annotations

import asyncio

from assistant.core.bus import EventBus
from assistant.plugins.builtin.pomodoro import PomodoroPlugin
from assistant.plugins.events import PomodoroPhaseChanged


async def test_runs_through_phases(bus: EventBus) -> None:
    phases: list[str] = []
    done = asyncio.Event()

    async def on_phase(event: PomodoroPhaseChanged) -> None:
        phases.append(event.phase)
        if event.phase == "done":
            done.set()

    bus.subscribe(PomodoroPhaseChanged, on_phase, name="test")
    plugin = PomodoroPlugin(bus)
    out = await plugin.execute(
        {"action": "start", "work_minutes": 0.0005, "break_minutes": 0.0005, "cycles": 2}
    )
    assert "Started" in out
    await asyncio.wait_for(done.wait(), timeout=3.0)
    assert phases == ["work", "break", "work", "done"]
    await plugin.aclose()


async def test_status_and_stop(bus: EventBus) -> None:
    plugin = PomodoroPlugin(bus)
    assert "No Pomodoro" in await plugin.execute({"action": "status"})
    await plugin.execute({"action": "start", "work_minutes": 10, "cycles": 1})
    assert "already running" in await plugin.execute({"action": "start"})
    assert "work" in await plugin.execute({"action": "status"})
    assert "stopped" in (await plugin.execute({"action": "stop"})).lower()
    await plugin.aclose()


async def test_invalid_cycles(bus: EventBus) -> None:
    plugin = PomodoroPlugin(bus)
    out = await plugin.execute({"action": "start", "cycles": 0})
    assert out.startswith("ERROR:")
