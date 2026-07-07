"""Timer plugin tests: countdowns fire bus events; list/cancel lifecycle."""

from __future__ import annotations

import asyncio

import pytest

from assistant.core.bus import EventBus
from assistant.plugins.builtin.timer import TimerPlugin
from assistant.plugins.events import TimerFired


@pytest.fixture
def timer(bus: EventBus) -> TimerPlugin:
    return TimerPlugin(bus)


async def test_set_timer_fires_event_on_the_bus(bus: EventBus, timer: TimerPlugin) -> None:
    fired: asyncio.Future[TimerFired] = asyncio.get_running_loop().create_future()

    async def handler(event: TimerFired) -> None:
        if not fired.done():
            fired.set_result(event)

    bus.subscribe(TimerFired, handler)

    reply = await timer.execute({"action": "set", "seconds": 0.05, "label": "tea"})
    assert reply == "Timer 'tea' set for 0.05 seconds."

    event = await asyncio.wait_for(fired, timeout=2.0)
    assert event.label == "tea"
    assert event.seconds == 0.05


async def test_list_shows_pending_and_clears_after_firing(timer: TimerPlugin) -> None:
    await timer.execute({"action": "set", "seconds": 30, "label": "long"})

    listing = await timer.execute({"action": "list"})
    assert "'long'" in listing

    await timer.execute({"action": "cancel", "label": "long"})
    assert await timer.execute({"action": "list"}) == "No timers pending."


async def test_cancel_prevents_firing(bus: EventBus, timer: TimerPlugin) -> None:
    seen: list[TimerFired] = []

    async def handler(event: TimerFired) -> None:
        seen.append(event)

    bus.subscribe(TimerFired, handler)

    await timer.execute({"action": "set", "seconds": 0.05, "label": "doomed"})
    assert (await timer.execute({"action": "cancel", "label": "doomed"})).startswith("Timer")

    await asyncio.sleep(0.15)
    assert seen == []


@pytest.mark.parametrize(
    ("arguments", "fragment"),
    [
        ({"action": "set"}, "'seconds' is required"),
        ({"action": "set", "seconds": "soon"}, "must be a number"),
        ({"action": "set", "seconds": -1}, "between 0 and"),
        ({"action": "set", "seconds": 999_999}, "between 0 and"),
        ({"action": "cancel"}, "'label' is required"),
        ({"action": "cancel", "label": "ghost"}, "no timer labeled"),
        ({"action": "explode"}, "action must be one of"),
    ],
)
async def test_invalid_input_is_an_error_string(
    timer: TimerPlugin, arguments: dict, fragment: str
) -> None:
    result = await timer.execute(arguments)
    assert result.startswith("ERROR:")
    assert fragment in result


async def test_duplicate_labels_are_rejected(timer: TimerPlugin) -> None:
    await timer.execute({"action": "set", "seconds": 30, "label": "dup"})
    result = await timer.execute({"action": "set", "seconds": 30, "label": "dup"})
    assert result.startswith("ERROR:") and "already exists" in result
    await timer.aclose()


async def test_aclose_cancels_pending_timers(bus: EventBus, timer: TimerPlugin) -> None:
    seen: list[TimerFired] = []

    async def handler(event: TimerFired) -> None:
        seen.append(event)

    bus.subscribe(TimerFired, handler)
    await timer.execute({"action": "set", "seconds": 0.05, "label": "shutdown"})

    await timer.aclose()
    await asyncio.sleep(0.15)

    assert seen == []
    assert await timer.execute({"action": "list"}) == "No timers pending."
