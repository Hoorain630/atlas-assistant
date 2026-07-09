"""End-to-end: text -> agent routing -> plugin -> response (all I/O mocked)."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from pipeline_fakes import ScriptedToolRouter, StubEchoPlugin, build_text_pipeline

from assistant.core.bus import EventBus
from assistant.llm.types import ChatMessage, ChatResult, ToolSpec, Usage


async def test_utterance_routes_through_plugin_to_response(bus: EventBus) -> None:
    plugin = StubEchoPlugin()
    router = ScriptedToolRouter(
        tool_name="echo", tool_args={"text": "hello"},
        final_text="Done - the tool echoed your text.",
    )
    pipeline, _registry = build_text_pipeline(bus, router, plugin=plugin)
    pipeline.start()
    try:
        response = await pipeline.run("please echo hello")
    finally:
        pipeline.stop()

    # The full chain ran: classify -> execution -> registry -> plugin -> answer.
    assert plugin.calls == [{"text": "hello"}]
    assert router.saw_tool_result == "echoed: hello"  # tool result fed back to the model
    assert response == "Done - the tool echoed your text."


async def test_pipeline_answers_without_tools_when_none_needed(bus: EventBus) -> None:
    class DirectRouter:
        async def generate(
            self,
            messages: Sequence[ChatMessage],
            *,
            provider: str | None = None,
            tools: Sequence[ToolSpec] = (),
            max_tokens: int | None = None,
        ) -> ChatResult:
            return ChatResult(
                message=ChatMessage.assistant("Hi there!"), model="m",
                provider="fake", finish_reason="stop", usage=Usage(),
            )

    pipeline, _registry = build_text_pipeline(bus, DirectRouter(), plugin=StubEchoPlugin())
    pipeline.start()
    try:
        assert await pipeline.run("hello") == "Hi there!"
    finally:
        pipeline.stop()


async def test_pipeline_times_out_gracefully(bus: EventBus) -> None:
    class HangingRouter:
        async def generate(self, *_a: Any, **_k: Any) -> ChatResult:
            import asyncio

            await asyncio.sleep(10)
            raise AssertionError("should have timed out")

    pipeline, _registry = build_text_pipeline(bus, HangingRouter(), plugin=StubEchoPlugin())
    pipeline._timeout = 0.2  # type: ignore[attr-defined]
    pipeline.start()
    try:
        response = await pipeline.run("do something")
    finally:
        pipeline.stop()
    assert "timed out" in response
