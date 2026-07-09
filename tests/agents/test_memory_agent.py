"""Memory agent: store vs recall heuristic and formatting."""

from __future__ import annotations

from typing import Any

from assistant.agents.memory import MemoryAgent, _strip_trigger
from assistant.core.bus import EventBus


class _Item:
    def __init__(self, kind: str, text: str) -> None:
        self.kind = kind
        self.text = text


class _Hit:
    def __init__(self, item: _Item) -> None:
        self.item = item


class FakeLongTerm:
    def __init__(self, recall: list[_Hit] | None = None) -> None:
        self.stored: list[tuple[str, str, float]] = []
        self._recall = recall or []
        self.recall_query: str | None = None

    async def store(self, *, text: str, kind: str, importance: float) -> Any:
        self.stored.append((text, kind, importance))

    async def recall(self, query: str, limit: int = 5) -> list[_Hit]:
        self.recall_query = query
        return self._recall


async def test_store_path(bus: EventBus) -> None:
    memory = FakeLongTerm()
    agent = MemoryAgent(bus, long_term=memory)
    reply = await agent.handle("remember that the wifi code is hunter2", {}, "t")
    assert memory.stored == [("the wifi code is hunter2", "fact", 0.7)]
    assert "hunter2" in reply


async def test_store_with_nothing_to_remember(bus: EventBus) -> None:
    memory = FakeLongTerm()
    agent = MemoryAgent(bus, long_term=memory)
    reply = await agent.handle("remember", {}, "t")
    assert memory.stored == []
    assert "nothing to remember" in reply.lower()


async def test_recall_path(bus: EventBus) -> None:
    memory = FakeLongTerm(recall=[_Hit(_Item("fact", "the wifi code is hunter2"))])
    agent = MemoryAgent(bus, long_term=memory)
    reply = await agent.handle("what is the wifi code", {}, "t")
    assert "hunter2" in reply and "[fact]" in reply
    assert memory.recall_query == "what is the wifi code"


async def test_recall_empty(bus: EventBus) -> None:
    agent = MemoryAgent(bus, long_term=FakeLongTerm(recall=[]))
    reply = await agent.handle("what is my favourite colour", {}, "t")
    assert "don't have anything" in reply.lower()


async def test_no_long_term(bus: EventBus) -> None:
    agent = MemoryAgent(bus, long_term=None)
    reply = await agent.handle("remember milk", {}, "t")
    assert "isn't enabled" in reply.lower()


def test_strip_trigger_variants() -> None:
    assert _strip_trigger("remember that X happened") == "X happened"
    assert _strip_trigger("note that Y") == "Y"
    assert _strip_trigger("don't forget to call mom") == "call mom"
