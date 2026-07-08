"""ResearchEngine: multi-source synthesis with citations, and error cases."""

from __future__ import annotations

from collections.abc import Sequence

import pytest

from assistant.llm.types import ChatMessage, ChatResult, ToolSpec, Usage
from assistant.web.errors import WebError
from assistant.web.research import ResearchEngine
from assistant.web.search import SearchResult


class FakeSearch:
    def __init__(self, results: list[SearchResult]) -> None:
        self._results = results

    async def search(self, query: str, *, max_results: int = 8) -> list[SearchResult]:
        return self._results

    async def news(self, query: str, *, max_results: int = 8) -> list[SearchResult]:
        return []


class FakeFetcher:
    def __init__(self, pages: dict[str, str]) -> None:
        self._pages = pages

    async def fetch(self, url: str) -> str:
        return self._pages.get(url, "")


class CaptureRouter:
    def __init__(self, reply: str) -> None:
        self.reply = reply
        self.prompt = ""

    async def generate(
        self,
        messages: Sequence[ChatMessage],
        *,
        provider: str | None = None,
        tools: Sequence[ToolSpec] = (),
        max_tokens: int | None = None,
    ) -> ChatResult:
        self.prompt = messages[-1].content
        return ChatResult(
            message=ChatMessage.assistant(self.reply),
            model="m",
            provider="p",
            finish_reason="stop",
            usage=Usage(),
        )


async def test_research_synthesizes_with_citations() -> None:
    results = [
        SearchResult("Tea", "https://a.example", "about tea"),
        SearchResult("More tea", "https://b.example", "more"),
    ]
    router = CaptureRouter("Tea is a popular beverage [1][2].")
    engine = ResearchEngine(
        router,  # type: ignore[arg-type]
        FakeSearch(results),
        FakeFetcher({"https://a.example": "Tea is brewed from leaves. " * 20}),
    )

    answer = await engine.research("what is tea")

    assert "Tea is a popular beverage [1][2]." in answer
    assert "Sources:" in answer
    assert "[1] Tea - https://a.example" in answer
    assert "[2] More tea - https://b.example" in answer
    # The fetched content (not just the snippet) reached the model.
    assert "brewed from leaves" in router.prompt


async def test_research_falls_back_to_snippet_when_fetch_fails() -> None:
    results = [SearchResult("Doc", "https://x.example", "the snippet text")]
    router = CaptureRouter("answer [1]")
    engine = ResearchEngine(router, FakeSearch(results), FakeFetcher({}))  # type: ignore[arg-type]
    await engine.research("q")
    assert "the snippet text" in router.prompt  # used the snippet as a fallback


async def test_research_no_results_raises() -> None:
    router = CaptureRouter("x")
    engine = ResearchEngine(router, FakeSearch([]), FakeFetcher({}))  # type: ignore[arg-type]
    with pytest.raises(WebError) as exc:
        await engine.research("q")
    assert exc.value.kind == "not_found"
