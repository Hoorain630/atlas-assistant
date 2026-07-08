"""Reasoning agent: multi-step fan-out over the bus, then synthesis."""

from __future__ import annotations

from conftest import FakeClassifier, RecordingAgent

from assistant.agents.coordinator import CoordinatorAgent
from assistant.agents.pipeline import AgentPipeline
from assistant.agents.reasoning import PlanStep, ReasoningAgent
from assistant.core.bus import EventBus


class FakePlanner:
    def __init__(self, steps: list[PlanStep]) -> None:
        self._steps = steps
        self.synthesized: tuple | None = None

    async def plan(self, instruction: str) -> list[PlanStep]:
        return self._steps

    async def synthesize(
        self, instruction: str, steps: list[PlanStep], results: list[str]
    ) -> str:
        self.synthesized = (steps, results)
        return "combined: " + " | ".join(results)


async def test_reasoning_dispatches_steps_to_specialists_and_synthesizes(bus: EventBus) -> None:
    steps = [PlanStep("execution", "open notes"), PlanStep("research", "look up tea facts")]
    planner = FakePlanner(steps)

    execution = RecordingAgent(bus, "execution", "notes opened")
    research = RecordingAgent(bus, "research", "tea is a leaf")
    reasoning = ReasoningAgent(bus, planner)
    coordinator = CoordinatorAgent(bus, FakeClassifier({}, default="reasoning"), task_timeout=5.0)
    pipeline = AgentPipeline(
        bus, [coordinator, reasoning, execution, research], turn_timeout=5.0
    )
    pipeline.start()

    response = await pipeline.run("open notes and tell me about tea")

    # Each step reached the right specialist, in order...
    assert execution.calls == ["open notes"]
    assert research.calls == ["look up tea facts"]
    # ...and their outputs were synthesized into one answer.
    assert "notes opened" in response
    assert "tea is a leaf" in response
    assert planner.synthesized is not None
    assert planner.synthesized[1] == ["[execution] notes opened", "[research] tea is a leaf"]
    pipeline.stop()


async def test_reasoning_step_timeout_does_not_hang(bus: EventBus) -> None:
    # A step targets an agent that isn't registered -> that step times out,
    # but reasoning still synthesizes from what it has.
    planner = FakePlanner([PlanStep("execution", "do it"), PlanStep("vision", "see it")])
    execution = RecordingAgent(bus, "execution", "did it")
    reasoning = ReasoningAgent(bus, planner, step_timeout=0.3)
    coordinator = CoordinatorAgent(bus, FakeClassifier({}, default="reasoning"), task_timeout=5.0)
    pipeline = AgentPipeline(bus, [coordinator, reasoning, execution], turn_timeout=5.0)
    pipeline.start()

    response = await pipeline.run("compound request")

    assert "did it" in response
    assert "timed out" in response  # the missing vision step
    pipeline.stop()
