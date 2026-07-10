"""Conversational continuity: TurnHistory + its flow through the pipeline."""

from __future__ import annotations

from collections.abc import Sequence

import pytest
from conftest import FakeClassifier, RecordingAgent

from assistant.agents.coordinator import CoordinatorAgent, LLMClassifier
from assistant.agents.execution import ExecutionAgent
from assistant.agents.history import CONTEXT_KEY, TurnHistory, context_block
from assistant.agents.pipeline import AgentPipeline
from assistant.core.bus import EventBus
from assistant.llm.types import ChatMessage, ChatResult, ToolSpec, Usage

# -- the pure history ---------------------------------------------------------


def test_history_records_and_renders() -> None:
    history = TurnHistory()
    assert history.is_empty
    assert history.render() == ""
    history.record("what's the weather in London?", "It's 18C and clear.")
    rendered = history.render()
    assert "User: what's the weather in London?" in rendered
    assert "Assistant: It's 18C and clear." in rendered
    assert not history.is_empty


def test_history_window_drops_oldest() -> None:
    history = TurnHistory(max_turns=2)
    for i in range(4):
        history.record(f"question {i}", f"answer {i}")
    rendered = history.render()
    assert "question 0" not in rendered and "question 1" not in rendered
    assert "question 2" in rendered and "question 3" in rendered
    assert len(history) == 2


def test_history_clips_verbose_entries_and_skips_blank() -> None:
    history = TurnHistory()
    history.record("q", "x" * 5000)
    assert len(history.render()) < 1000  # clipped
    history.record("   ", "  ")  # nothing to keep
    assert len(history) == 1
    history.clear()
    assert history.is_empty


def test_invalid_window_rejected() -> None:
    with pytest.raises(ValueError):
        TurnHistory(max_turns=0)


def test_context_block_mentions_referring_back() -> None:
    block = context_block("User: hi\nAssistant: hello")
    assert "Recent conversation" in block and "refer" in block


# -- flow through the pipeline -------------------------------------------------


async def test_second_turn_carries_the_first(bus: EventBus) -> None:
    history = TurnHistory()
    worker = RecordingAgent(bus, "execution", output="It's 18C in London.")
    pipeline = AgentPipeline(
        bus,
        [CoordinatorAgent(bus, FakeClassifier({}), history=history), worker],
        history=history,
    )
    pipeline.start()
    try:
        await pipeline.run("what's the weather in London?")
        await pipeline.run("and tomorrow?")
    finally:
        pipeline.stop()

    assert worker.contexts[0] == {}  # first turn: nothing to refer to
    follow_up = worker.contexts[1].get(CONTEXT_KEY, "")
    assert "weather in London" in follow_up      # the follow-up sees turn 1
    assert "It's 18C in London." in follow_up    # including what was answered


# -- classifier + execution use the history -----------------------------------


class CaptureRouter:
    def __init__(self, reply: str) -> None:
        self.reply = reply
        self.system = ""

    async def generate(
        self,
        messages: Sequence[ChatMessage],
        *,
        provider: str | None = None,
        tools: Sequence[ToolSpec] = (),
        max_tokens: int | None = None,
    ) -> ChatResult:
        self.system = messages[0].content
        return ChatResult(
            message=ChatMessage.assistant(self.reply), model="m",
            provider="p", finish_reason="stop", usage=Usage(),
        )


async def test_classifier_sees_history() -> None:
    history = TurnHistory()
    router = CaptureRouter('{"agent": "research", "reason": "follow-up"}')
    classifier = LLMClassifier(router, history=history)  # type: ignore[arg-type]

    await classifier.classify("what's the weather in London?")
    assert "Recent conversation" not in router.system  # nothing yet

    history.record("what's the weather in London?", "18C and clear.")
    route = await classifier.classify("and tomorrow?")
    assert route.agent == "research"
    assert "weather in London" in router.system  # history reached the prompt


class NoTools:
    def tool_specs(self) -> tuple[ToolSpec, ...]:
        return ()


async def test_execution_agent_prepends_history(bus: EventBus) -> None:
    router = CaptureRouter("Tomorrow looks similar.")
    agent = ExecutionAgent(bus, router=router, registry=NoTools())  # type: ignore[arg-type]

    await agent.handle("and tomorrow?", {CONTEXT_KEY: "User: weather?\nAssistant: 18C."}, "t")
    assert "User: weather?" in router.system

    await agent.handle("hello", {}, "t2")
    assert "Recent conversation" not in router.system  # no history -> clean prompt