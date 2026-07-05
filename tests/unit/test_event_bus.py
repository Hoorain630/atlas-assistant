"""Tests for the async event bus: dispatch, wildcards, error isolation."""

import pytest

from atlas.core.errors import EventBusError
from atlas.events.bus import EventBus
from atlas.events.envelope import Event, EventPriority
from atlas.models.health import HealthState


async def _started_bus() -> EventBus:
    bus = EventBus()
    await bus.start()
    return bus


async def test_exact_topic_delivery() -> None:
    bus = await _started_bus()
    received: list[Event] = []

    async def handler(event: Event) -> None:
        received.append(event)

    bus.subscribe("plugin.loaded", handler)
    await bus.publish(Event(topic="plugin.loaded", payload={"plugin_id": "x"}))
    assert len(received) == 1
    assert received[0].payload["plugin_id"] == "x"


async def test_wildcard_and_star_subscriptions() -> None:
    bus = await _started_bus()
    seen: list[str] = []

    async def prefix_handler(event: Event) -> None:
        seen.append(f"prefix:{event.topic}")

    async def star_handler(event: Event) -> None:
        seen.append(f"star:{event.topic}")

    bus.subscribe("plugin.*", prefix_handler)
    bus.subscribe("*", star_handler)
    await bus.publish(Event(topic="plugin.loaded"))
    await bus.publish(Event(topic="system.startup"))
    assert "prefix:plugin.loaded" in seen
    assert "prefix:system.startup" not in seen
    assert seen.count("star:plugin.loaded") == 1
    assert seen.count("star:system.startup") == 1


async def test_failing_handler_is_isolated_and_reported() -> None:
    bus = await _started_bus()
    outcomes: list[str] = []

    async def bad(event: Event) -> None:
        raise RuntimeError("boom")

    async def good(event: Event) -> None:
        outcomes.append("good ran")

    async def error_listener(event: Event) -> None:
        outcomes.append(f"error:{event.payload['failed_topic']}")

    bus.subscribe("task.created", bad)
    bus.subscribe("task.created", good)
    bus.subscribe("system.error", error_listener)
    await bus.publish(Event(topic="task.created"))

    assert "good ran" in outcomes
    assert "error:task.created" in outcomes
    assert bus.health().state is HealthState.OK
    assert "1 handler failure" in bus.health().detail


async def test_error_in_error_handler_does_not_recurse() -> None:
    bus = await _started_bus()

    async def broken_error_listener(event: Event) -> None:
        raise RuntimeError("even the error handler fails")

    bus.subscribe("system.error", broken_error_listener)
    bus.subscribe("system.error", broken_error_listener)

    async def bad(event: Event) -> None:
        raise ValueError("original failure")

    bus.subscribe("anything", bad)
    await bus.publish(Event(topic="anything"))  # must not raise or hang


async def test_unsubscribe_stops_delivery() -> None:
    bus = await _started_bus()
    received: list[Event] = []

    async def handler(event: Event) -> None:
        received.append(event)

    unsubscribe = bus.subscribe("a.b", handler)
    await bus.publish(Event(topic="a.b"))
    unsubscribe()
    unsubscribe()  # idempotent
    await bus.publish(Event(topic="a.b"))
    assert len(received) == 1


async def test_publish_before_start_raises() -> None:
    bus = EventBus()
    with pytest.raises(EventBusError, match="not running"):
        await bus.publish(Event(topic="x"))
    assert bus.health().state is HealthState.FAILING


async def test_emit_is_drained_by_stop() -> None:
    bus = await _started_bus()
    received: list[Event] = []

    async def handler(event: Event) -> None:
        received.append(event)

    bus.subscribe("fire.forget", handler)
    bus.emit(Event(topic="fire.forget"))
    await bus.stop()
    assert len(received) == 1


def test_envelope_defaults() -> None:
    event = Event(topic="t")
    assert event.priority is EventPriority.NORMAL
    assert event.event_id != Event(topic="t").event_id
    assert event.timestamp.tzinfo is not None
