"""Execution agent resilience to flaky provider tool-calling."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from assistant.agents.execution import ExecutionAgent
from assistant.core.bus import EventBus
from assistant.llm.errors import ProviderError
from assistant.llm.types import ChatMessage, ChatResult, ToolSpec, Usage


class ToolFlakyRouter:
    """Rejects tool-enabled requests (like Groq's HTTP 400 tool_use_failed)."""

    def __init__(self) -> None:
        self.tool_calls: list[bool] = []

    async def generate(
        self,
        messages: Sequence[ChatMessage],
        *,
        provider: str | None = None,
        tools: Sequence[ToolSpec] = (),
        max_tokens: int | None = None,
    ) -> ChatResult:
        self.tool_calls.append(bool(tools))
        if tools:
            raise ProviderError("tool_use_failed", provider="groq")
        return ChatResult(
            message=ChatMessage.assistant("2 + 2 = 4"),
            model="m",
            provider="groq",
            finish_reason="stop",
            usage=Usage(),
        )


class OneToolRegistry:
    def tool_specs(self) -> tuple[ToolSpec, ...]:
        schema = {"type": "object", "properties": {}}
        return (ToolSpec(name="calc", description="", parameters=schema),)

    async def execute(self, call: Any) -> Any:  # pragma: no cover - not reached here
        raise AssertionError("execute should not run on the no-tools retry")


async def test_execution_retries_without_tools_on_provider_error(bus: EventBus) -> None:
    router = ToolFlakyRouter()
    agent = ExecutionAgent(bus, router=router, registry=OneToolRegistry())  # type: ignore[arg-type]

    result = await agent.handle("what is 2+2?", {}, "turn-1")

    assert result == "2 + 2 = 4"
    # First attempt with tools failed, second attempt without tools succeeded.
    assert router.tool_calls == [True, False]


async def test_execution_reraises_when_no_tools_left(bus: EventBus) -> None:
    class AlwaysFails:
        async def generate(self, messages: Any, **_kw: Any) -> ChatResult:
            raise ProviderError("provider down", provider="groq")

    class NoTools:
        def tool_specs(self) -> tuple[ToolSpec, ...]:
            return ()

    agent = ExecutionAgent(bus, router=AlwaysFails(), registry=NoTools())  # type: ignore[arg-type]
    # SpecialistAgent wraps the raised ProviderError into a failed TaskCompleted,
    # but handle() itself should propagate when there are no tools to drop.
    import pytest

    with pytest.raises(ProviderError):
        await agent.handle("hi", {}, "turn-2")
