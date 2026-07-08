"""Research agent: uses the engine, falls back to model knowledge on failure."""

from __future__ import annotations

from collections.abc import Sequence

from assistant.agents.research import ResearchAgent
from assistant.core.bus import EventBus
from assistant.llm.types import ChatMessage, ChatResult, ToolSpec, Usage
from assistant.web.errors import WebError


class FakeRouter:
    def __init__(self, reply: str) -> None:
        self.reply = reply
        self.called = False

    async def generate(
        self,
        messages: Sequence[ChatMessage],
        *,
        provider: str | None = None,
        tools: Sequence[ToolSpec] = (),
        max_tokens: int | None = None,
    ) -> ChatResult:
        self.called = True
        return ChatResult(
            message=ChatMessage.assistant(self.reply),
            model="m",
            provider="p",
            finish_reason="stop",
            usage=Usage(),
        )


class OkEngine:
    async def research(self, query: str) -> str:
        return "Synthesized answer [1].\n\nSources:\n[1] Doc - https://x"


class FailingEngine:
    async def research(self, query: str) -> str:
        raise WebError("search rate-limited", kind="rate_limited")


async def test_uses_engine_when_available(bus: EventBus) -> None:
    router = FakeRouter("fallback")
    agent = ResearchAgent(bus, router=router, engine=OkEngine())  # type: ignore[arg-type]
    result = await agent.handle("what is X", {}, "t")
    assert "Synthesized answer [1]." in result
    assert "Sources:" in result
    assert router.called is False  # the engine answered; no fallback needed


async def test_falls_back_to_model_on_web_error(bus: EventBus) -> None:
    router = FakeRouter("From what I know, X is ...")
    agent = ResearchAgent(bus, router=router, engine=FailingEngine())  # type: ignore[arg-type]
    result = await agent.handle("what is X", {}, "t")
    assert result == "From what I know, X is ..."
    assert router.called is True


async def test_no_engine_uses_model(bus: EventBus) -> None:
    router = FakeRouter("model answer")
    agent = ResearchAgent(bus, router=router, engine=None)
    assert await agent.handle("q", {}, "t") == "model answer"
