"""recall_context: long-term memories as a system block, failing soft."""

from __future__ import annotations

from dataclasses import dataclass

from assistant.memory.recall import recall_context


@dataclass
class _Item:
    kind: str
    text: str


@dataclass
class _Hit:
    item: _Item


class FakeLongTerm:
    def __init__(self, hits: list[_Hit] | None = None, *, raises: bool = False) -> None:
        self._hits = hits or []
        self._raises = raises

    async def recall(self, query: str) -> list[_Hit]:
        if self._raises:
            raise RuntimeError("chroma is down")
        return self._hits


async def test_none_store_returns_none() -> None:
    assert await recall_context(None, "anything") is None


async def test_no_hits_returns_none() -> None:
    assert await recall_context(FakeLongTerm([]), "q") is None  # type: ignore[arg-type]


async def test_hits_render_as_system_block() -> None:
    hits = [_Hit(_Item("preference", "likes tea")), _Hit(_Item("fact", "lives in Lahore"))]
    block = await recall_context(FakeLongTerm(hits), "q")  # type: ignore[arg-type]
    assert block is not None
    assert block.role == "system"
    assert "likes tea" in block.content
    assert "[preference]" in block.content


async def test_recall_failure_degrades_to_none() -> None:
    # A backend failure must never block a turn.
    assert await recall_context(FakeLongTerm(raises=True), "q") is None  # type: ignore[arg-type]
