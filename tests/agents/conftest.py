"""Shared fixtures and fakes for agent-layer tests."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from typing import Any

import pytest

from assistant.agents.base import SpecialistAgent
from assistant.agents.coordinator import Route
from assistant.core.bus import EventBus
from assistant.core.events import Event


@pytest.fixture
async def bus() -> AsyncIterator[EventBus]:
    event_bus = EventBus()
    yield event_bus
    await event_bus.aclose()


class FakeClassifier:
    """Keyword-based routing so tests are deterministic (no LLM)."""

    def __init__(self, mapping: dict[str, str], *, default: str = "execution") -> None:
        self._mapping = mapping
        self._default = default

    async def classify(self, text: str) -> Route:
        lowered = text.lower()
        for keyword, agent in self._mapping.items():
            if keyword in lowered:
                return Route(agent, f"matched {keyword!r}")
        return Route(self._default, "default")


class RecordingAgent(SpecialistAgent):
    """A specialist that records what it was asked and returns canned output."""

    def __init__(self, bus: EventBus, name: str, output: str = "done") -> None:
        super().__init__(bus)
        self.name = name
        self._output = output
        self.calls: list[str] = []
        self.contexts: list[dict[str, Any]] = []

    async def handle(self, instruction: str, context: dict[str, Any], turn_id: str) -> str:
        self.calls.append(instruction)
        self.contexts.append(dict(context))
        return f"[{self.name}] {self._output}"


class Collector:
    """Eagerly subscribes and lets a test await a matching event (race-free)."""

    def __init__(self, bus: EventBus, event_type: type[Event]) -> None:
        self.events: list[Any] = []
        self._new = asyncio.Event()
        self._bus = bus
        self._sub = bus.subscribe(event_type, self._on, name="test-collector")

    async def _on(self, event: Event) -> None:
        self.events.append(event)
        self._new.set()

    async def wait_for(self, predicate: Any = lambda _e: True, *, timeout: float = 3.0) -> Any:
        loop = asyncio.get_running_loop()
        deadline = loop.time() + timeout
        while True:
            for event in list(self.events):
                if predicate(event):
                    return event
            self._new.clear()
            for event in list(self.events):  # re-check to avoid a lost wakeup
                if predicate(event):
                    return event
            await asyncio.wait_for(self._new.wait(), max(0.01, deadline - loop.time()))

    def close(self) -> None:
        self._bus.unsubscribe(self._sub)
