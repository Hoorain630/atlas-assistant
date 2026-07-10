"""Coordinator/Planner: classify an utterance and route it to a specialist.

The coordinator dispatches exactly one top-level task per turn - to a single
specialist, or to the Reasoning agent for compound requests (which fans out
further). It awaits that task's completion and publishes the final
:class:`TurnCompleted`.
"""

from __future__ import annotations

import asyncio
import json
import re
from dataclasses import dataclass
from typing import Protocol

from loguru import logger

from assistant.agents.base import Agent, Awaiter, new_id
from assistant.agents.events import (
    IntentClassified,
    TaskCompleted,
    TaskDispatched,
    TurnCompleted,
    UtteranceReceived,
)
from assistant.agents.history import CONTEXT_KEY, TurnHistory, context_block
from assistant.core.bus import EventBus
from assistant.llm.errors import ProviderError
from assistant.llm.router import ModelRouter
from assistant.llm.types import ChatMessage

# What each specialist is for. Drives classification and is the single source
# of truth for the routable agents (voice is state-only, not a target).
AGENT_CATALOG: dict[str, str] = {
    "execution": (
        "Perform actions on the user's Windows machine or answer directly: open/close "
        "apps, files and windows, system control, clipboard, media, screenshots, running "
        "allowed commands. Anything the user wants DONE, and general chit-chat."
    ),
    "research": (
        "Questions needing world knowledge or external/live information: facts, "
        "definitions, explanations, weather, news, 'what is', 'who is', 'how do I'."
    ),
    "vision": (
        "Anything about what is currently on the user's screen: 'what's on my screen', "
        "'read this', 'describe what you see', screenshots, on-screen text."
    ),
    "memory": (
        "Recall or store personal facts and preferences: 'remember that...', "
        "'what did I tell you about...', 'what's my...'."
    ),
    "reasoning": (
        "Compound or multi-step requests that need several specialists in sequence, "
        "e.g. 'find X then open Y', 'summarize my screen and remember it'."
    ),
}

_DEFAULT_AGENT = "execution"  # tool-capable general fallback when unsure


@dataclass(frozen=True)
class Route:
    agent: str
    reason: str = ""


class Classifier(Protocol):
    """Decides which specialist handles an utterance."""

    async def classify(self, text: str) -> Route: ...


class LLMClassifier:
    """Intent classification via the LLM, returning a routed :class:`Route`.

    With a shared :class:`TurnHistory`, recent turns are included so elliptical
    follow-ups ("and tomorrow?") classify by what they refer to, not by their
    literal words.
    """

    def __init__(
        self,
        router: ModelRouter,
        *,
        provider: str | None = None,
        history: TurnHistory | None = None,
    ) -> None:
        self._router = router
        self._provider = provider
        self._history = history
        catalog = "\n".join(f"- {name}: {desc}" for name, desc in AGENT_CATALOG.items())
        self._system = (
            "You are the routing coordinator for a Windows AI assistant. Classify the "
            "user's message and choose exactly one specialist agent to handle it.\n\n"
            f"Agents:\n{catalog}\n\n"
            'Reply with ONLY a JSON object: {"agent": "<one of '
            f"{', '.join(AGENT_CATALOG)}>\", \"reason\": \"<brief>\"}}."
        )

    async def classify(self, text: str) -> Route:
        system = self._system
        if self._history is not None and not self._history.is_empty:
            system += context_block(self._history.render())
        messages = [ChatMessage.system(system), ChatMessage.user(text)]
        try:
            result = await self._router.generate(
                messages, provider=self._provider, max_tokens=150
            )
        except ProviderError:
            logger.opt(exception=True).warning("Classifier LLM failed; using default route")
            return Route(_DEFAULT_AGENT, "classifier unavailable")
        return _parse_route(result.message.content)


def _parse_route(content: str) -> Route:
    match = re.search(r"\{.*\}", content, re.DOTALL)
    if match is not None:
        try:
            data = json.loads(match.group())
            agent = str(data.get("agent", "")).strip().lower()
            if agent in AGENT_CATALOG:
                return Route(agent, str(data.get("reason", "")))
        except (json.JSONDecodeError, ValueError, AttributeError):
            pass
    # Last resort: a bare agent name mentioned in the text.
    lowered = content.lower()
    for name in AGENT_CATALOG:
        if name in lowered:
            return Route(name, "name match")
    logger.warning("Unparseable classification {!r}; routing to {}", content[:80], _DEFAULT_AGENT)
    return Route(_DEFAULT_AGENT, "unparseable classification")


class CoordinatorAgent(Agent):
    """Entry orchestrator: utterance -> route -> await specialist -> response."""

    name = "coordinator"

    def __init__(
        self,
        bus: EventBus,
        classifier: Classifier,
        *,
        task_timeout: float = 90.0,
        history: TurnHistory | None = None,
    ) -> None:
        super().__init__(bus)
        self._classifier = classifier
        self._timeout = task_timeout
        self._history = history
        self._awaiter = Awaiter()

    def _subscribe(self) -> None:
        self._on(UtteranceReceived, self._on_utterance)
        self._on(TaskCompleted, self._on_task_completed)

    def stop(self) -> None:
        self._awaiter.cancel_all()
        super().stop()

    async def _on_utterance(self, event: UtteranceReceived) -> None:
        route = await self._classifier.classify(event.text)
        await self.bus.publish(
            IntentClassified(
                turn_id=event.turn_id, text=event.text, agent=route.agent, reason=route.reason
            )
        )
        logger.info("Routed turn to '{}' ({})", route.agent, route.reason)

        context: dict[str, str] = {}
        if self._history is not None and not self._history.is_empty:
            context[CONTEXT_KEY] = self._history.render()

        task_id = new_id()
        future = self._awaiter.expect(task_id)
        await self.bus.publish(
            TaskDispatched(
                turn_id=event.turn_id,
                task_id=task_id,
                agent=route.agent,
                instruction=event.text,
                context=context,
            )
        )
        try:
            completed: TaskCompleted = await asyncio.wait_for(future, self._timeout)
            text = completed.output
        except TimeoutError:
            self._awaiter.resolve(task_id, None)  # drop the stale slot
            text = f"[coordinator] the {route.agent} agent timed out."
        await self.bus.publish(
            TurnCompleted(turn_id=event.turn_id, text=text, agent=route.agent)
        )

    async def _on_task_completed(self, event: TaskCompleted) -> None:
        # Only resolves the coordinator's own top-level tasks; sub-tasks that
        # the Reasoning agent owns are ignored here (unknown id -> no-op).
        self._awaiter.resolve(event.task_id, event)
