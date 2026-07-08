"""Coordinator intent classification (LLM parsing + fallbacks)."""

from __future__ import annotations

from collections.abc import Sequence

from assistant.agents.coordinator import LLMClassifier, _parse_route
from assistant.llm.types import ChatMessage, ChatResult, ToolSpec, Usage


class StubRouter:
    def __init__(self, content: str) -> None:
        self.content = content

    async def generate(
        self,
        messages: Sequence[ChatMessage],
        *,
        provider: str | None = None,
        tools: Sequence[ToolSpec] = (),
        max_tokens: int | None = None,
    ) -> ChatResult:
        return ChatResult(
            message=ChatMessage.assistant(self.content),
            model="stub",
            provider="stub",
            finish_reason="stop",
            usage=Usage(),
        )


async def test_classifier_parses_clean_json() -> None:
    router = StubRouter('{"agent": "research", "reason": "weather is external info"}')
    route = await LLMClassifier(router).classify("what's the weather")  # type: ignore[arg-type]
    assert route.agent == "research"


async def test_classifier_parses_json_in_code_fence() -> None:
    router = StubRouter('Sure!\n```json\n{"agent": "vision"}\n```')
    route = await LLMClassifier(router).classify("what's on my screen")  # type: ignore[arg-type]
    assert route.agent == "vision"


def test_parse_route_accepts_valid_agent() -> None:
    assert _parse_route('{"agent": "memory"}').agent == "memory"


def test_parse_route_rejects_unknown_agent_falls_back() -> None:
    assert _parse_route('{"agent": "banana"}').agent == "execution"


def test_parse_route_name_match_when_no_json() -> None:
    assert _parse_route("this should go to the vision agent").agent == "vision"


def test_parse_route_garbage_defaults_to_execution() -> None:
    assert _parse_route("!!! no idea !!!").agent == "execution"
