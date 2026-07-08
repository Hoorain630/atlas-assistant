"""End-to-end routing through the agent pipeline with mocked specialists."""

from __future__ import annotations

from typing import Any

from conftest import Collector, FakeClassifier, RecordingAgent

from assistant.agents.base import SpecialistAgent
from assistant.agents.coordinator import CoordinatorAgent
from assistant.agents.events import IntentClassified
from assistant.agents.pipeline import AgentPipeline
from assistant.core.bus import EventBus

_ROUTES = {"open": "execution", "spotify": "execution", "weather": "research", "who": "research"}


def _pipeline(bus: EventBus, *specialists: SpecialistAgent, timeout: float = 5.0) -> AgentPipeline:
    coordinator = CoordinatorAgent(bus, FakeClassifier(_ROUTES), task_timeout=timeout)
    pipeline = AgentPipeline(bus, [coordinator, *specialists], turn_timeout=timeout)
    pipeline.start()
    return pipeline


async def test_open_spotify_routes_to_execution(bus: EventBus) -> None:
    execution = RecordingAgent(bus, "execution", "opened Spotify")
    research = RecordingAgent(bus, "research")
    pipeline = _pipeline(bus, execution, research)

    response = await pipeline.run("open Spotify")

    assert "opened Spotify" in response
    assert execution.calls == ["open Spotify"]
    assert research.calls == []  # not the researcher's job
    pipeline.stop()


async def test_weather_routes_to_research(bus: EventBus) -> None:
    execution = RecordingAgent(bus, "execution")
    research = RecordingAgent(bus, "research", "I can't fetch live weather yet")
    pipeline = _pipeline(bus, execution, research)

    response = await pipeline.run("what's the weather today")

    assert "live weather" in response
    assert research.calls == ["what's the weather today"]
    assert execution.calls == []
    pipeline.stop()


async def test_unknown_falls_back_to_default_agent(bus: EventBus) -> None:
    execution = RecordingAgent(bus, "execution", "sure")
    pipeline = _pipeline(bus, execution)

    response = await pipeline.run("tell me a joke")  # no keyword -> default (execution)

    assert "sure" in response
    assert execution.calls == ["tell me a joke"]
    pipeline.stop()


async def test_pipeline_publishes_routing_decision(bus: EventBus) -> None:
    execution = RecordingAgent(bus, "execution")
    collector = Collector(bus, IntentClassified)
    pipeline = _pipeline(bus, execution)

    await pipeline.run("open Spotify")
    event = await collector.wait_for(lambda e: e.text == "open Spotify")

    assert event.agent == "execution"
    collector.close()
    pipeline.stop()


async def test_specialist_error_is_isolated_into_the_response(bus: EventBus) -> None:
    class BoomAgent(SpecialistAgent):
        name = "execution"

        async def handle(self, instruction: str, context: dict[str, Any], turn_id: str) -> str:
            raise RuntimeError("kaboom")

    pipeline = _pipeline(bus, BoomAgent(bus))

    response = await pipeline.run("do something")  # must not hang or crash

    assert "error" in response.lower()
    assert "kaboom" in response
    pipeline.stop()


async def test_missing_specialist_times_out_gracefully(bus: EventBus) -> None:
    # Route to 'research' but register no research agent -> coordinator times out.
    coordinator = CoordinatorAgent(bus, FakeClassifier(_ROUTES), task_timeout=0.3)
    pipeline = AgentPipeline(bus, [coordinator], turn_timeout=5.0)
    pipeline.start()

    response = await pipeline.run("what's the weather")

    assert "timed out" in response.lower()
    pipeline.stop()
