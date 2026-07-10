"""The agent pipeline: wire every agent to the bus and drive one turn.

``run(utterance)`` publishes :class:`UtteranceReceived`, waits for the
matching :class:`TurnCompleted`, and returns the text - the drop-in
replacement for the single-LLM chat turn. Agents are constructed here (the
composition root for the agent layer) but only ever talk over the bus.
"""

from __future__ import annotations

import asyncio

from loguru import logger

from assistant.agents.base import Agent, Awaiter, new_id
from assistant.agents.coordinator import CoordinatorAgent, LLMClassifier
from assistant.agents.events import TurnCompleted, UtteranceReceived
from assistant.agents.execution import ExecutionAgent
from assistant.agents.history import TurnHistory
from assistant.agents.memory import MemoryAgent
from assistant.agents.reasoning import LLMPlanner, ReasoningAgent
from assistant.agents.research import ResearchAgent
from assistant.agents.vision import VisionAgent
from assistant.agents.voice import VoiceAgent
from assistant.core.bus import EventBus, Subscription
from assistant.core.container import Container
from assistant.web.research import PageFetcher, ResearchEngine
from assistant.web.search import DdgsSearch


class AgentPipeline:
    """Owns the agent set and turns utterances into responses."""

    def __init__(
        self,
        bus: EventBus,
        agents: list[Agent],
        *,
        voice_agent: VoiceAgent | None = None,
        turn_timeout: float = 120.0,
        history: TurnHistory | None = None,
    ) -> None:
        self._bus = bus
        self._agents = agents
        self._voice = voice_agent
        self._timeout = turn_timeout
        self._history = history
        self._awaiter = Awaiter()
        self._subscription: Subscription | None = None

    @property
    def voice_state(self) -> str:
        return self._voice.state if self._voice is not None else "idle"

    def start(self) -> None:
        for agent in self._agents:
            agent.start()
        self._subscription = self._bus.subscribe(
            TurnCompleted, self._on_turn, name="agent-pipeline"
        )

    def stop(self) -> None:
        if self._subscription is not None:
            self._bus.unsubscribe(self._subscription)
            self._subscription = None
        self._awaiter.cancel_all()
        for agent in self._agents:
            agent.stop()

    async def run(self, utterance: str) -> str:
        """Route one utterance through the agents and return the response."""
        turn_id = new_id()
        future = self._awaiter.expect(turn_id)
        await self._bus.publish(UtteranceReceived(turn_id=turn_id, text=utterance))
        try:
            completed: TurnCompleted = await asyncio.wait_for(future, self._timeout)
        except TimeoutError:
            self._awaiter.resolve(turn_id, None)
            logger.warning("Turn {} timed out after {}s", turn_id, self._timeout)
            return "[pipeline] sorry, that took too long and timed out."
        if self._history is not None:
            self._history.record(utterance, completed.text)  # context for follow-ups
        return completed.text

    async def _on_turn(self, event: TurnCompleted) -> None:
        self._awaiter.resolve(event.turn_id, event)


def build_pipeline(container: Container, *, provider: str | None = None) -> AgentPipeline:
    """Construct the full agent pipeline from container capabilities."""
    bus = container.bus
    router = container.llm
    # Shared conversational context: the pipeline records each turn, the
    # classifier routes follow-ups by what they refer to, and the coordinator
    # hands the transcript to specialists via TaskDispatched.context.
    history = TurnHistory()
    classifier = LLMClassifier(router, provider=provider, history=history)
    planner = LLMPlanner(router, provider=provider)

    research_engine = ResearchEngine(
        router,
        DdgsSearch(),
        PageFetcher(),
        provider=container.settings.web.research_provider or provider,
        max_sources=container.settings.web.research_max_sources,
    )

    voice = VoiceAgent(bus)
    agents: list[Agent] = [
        CoordinatorAgent(bus, classifier, history=history),
        ExecutionAgent(bus, router=router, registry=container.plugins, provider=provider),
        ResearchAgent(bus, router=router, engine=research_engine, provider=provider),
        VisionAgent(bus, registry=container.plugins),
        MemoryAgent(bus, long_term=container.long_term),
        ReasoningAgent(bus, planner),
        voice,
    ]
    return AgentPipeline(bus, agents, voice_agent=voice, history=history)
