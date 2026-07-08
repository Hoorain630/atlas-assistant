"""Awaiter correlation and specialist completion semantics."""

from __future__ import annotations

import asyncio
from typing import Any

from conftest import Collector

from assistant.agents.base import Awaiter, SpecialistAgent
from assistant.agents.events import TaskCompleted, TaskDispatched
from assistant.core.bus import EventBus


async def test_awaiter_resolves_registered_future() -> None:
    awaiter = Awaiter()
    future = awaiter.expect("k")
    assert awaiter.resolve("k", 42) is True
    assert await future == 42


async def test_awaiter_ignores_unknown_key() -> None:
    awaiter = Awaiter()
    assert awaiter.resolve("nope", 1) is False


async def test_awaiter_cancel_all() -> None:
    awaiter = Awaiter()
    future = awaiter.expect("k")
    awaiter.cancel_all()
    assert future.cancelled()


async def test_specialist_ignores_tasks_for_other_agents(bus: EventBus) -> None:
    class Spy(SpecialistAgent):
        name = "vision"

        def __init__(self, event_bus: EventBus) -> None:
            super().__init__(event_bus)
            self.handled = 0

        async def handle(self, instruction: str, context: dict[str, Any], turn_id: str) -> str:
            self.handled += 1
            return "ok"

    spy = Spy(bus)
    spy.start()
    collector = Collector(bus, TaskCompleted)

    await bus.publish(
        TaskDispatched(turn_id="t", task_id="1", agent="execution", instruction="not mine")
    )
    await asyncio.sleep(0.05)
    assert spy.handled == 0  # addressed to a different agent

    await bus.publish(
        TaskDispatched(turn_id="t", task_id="2", agent="vision", instruction="mine")
    )
    completed = await collector.wait_for(lambda e: e.task_id == "2")
    assert spy.handled == 1
    assert completed.ok is True
    collector.close()


async def test_specialist_failure_reports_not_ok(bus: EventBus) -> None:
    class Boom(SpecialistAgent):
        name = "execution"

        async def handle(self, instruction: str, context: dict[str, Any], turn_id: str) -> str:
            raise ValueError("nope")

    Boom(bus).start()
    collector = Collector(bus, TaskCompleted)

    await bus.publish(
        TaskDispatched(turn_id="t", task_id="9", agent="execution", instruction="x")
    )
    completed = await collector.wait_for(lambda e: e.task_id == "9")

    assert completed.ok is False
    assert "nope" in completed.output
    collector.close()
