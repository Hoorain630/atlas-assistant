"""Agent base classes and request/response correlation over the bus.

Because agents talk only through the (fire-and-forget) event bus, a component
that dispatches a request and needs its reply uses an :class:`Awaiter`: it
registers a future under a correlation id *before* publishing, and a separate
event handler resolves that future when the matching completion arrives.
"""

from __future__ import annotations

import asyncio
from abc import ABC, abstractmethod
from collections.abc import Awaitable, Callable
from typing import Any
from uuid import uuid4

from loguru import logger

from assistant.agents.events import TaskCompleted, TaskDispatched
from assistant.core.bus import EventBus, Subscription
from assistant.core.events import Event
from assistant.llm.errors import ProviderError


def _friendly_provider_failure(exc: ProviderError) -> str:
    """A short, speakable line for a model-provider failure."""
    if exc.status_code == 429:
        return (
            "I've hit my request limit with the language-model provider. "
            "Give me a few minutes and ask again."
        )
    if exc.retryable:
        return "I couldn't reach the language model just now - please try that again."
    return "The language-model request failed - check the provider settings and logs."


def new_id() -> str:
    return uuid4().hex


class Awaiter:
    """Correlates request/response over pub/sub via id-keyed futures."""

    def __init__(self) -> None:
        self._pending: dict[str, asyncio.Future[Any]] = {}

    def expect(self, key: str) -> asyncio.Future[Any]:
        """Register a future for *key*; call before publishing the request."""
        future: asyncio.Future[Any] = asyncio.get_running_loop().create_future()
        self._pending[key] = future
        return future

    def resolve(self, key: str, value: Any) -> bool:
        """Resolve the future for *key*; no-op if nothing is waiting on it."""
        future = self._pending.pop(key, None)
        if future is not None and not future.done():
            future.set_result(value)
            return True
        return False

    def cancel_all(self) -> None:
        for future in self._pending.values():
            if not future.done():
                future.cancel()
        self._pending.clear()


class Agent(ABC):
    """A long-lived bus participant. Subclasses wire handlers in ``_subscribe``."""

    name: str

    def __init__(self, bus: EventBus) -> None:
        self.bus = bus
        self._subscriptions: list[Subscription] = []

    def start(self) -> None:
        """Register the agent's event handlers (call within the event loop)."""
        self._subscribe()

    def stop(self) -> None:
        for subscription in self._subscriptions:
            self.bus.unsubscribe(subscription)
        self._subscriptions.clear()

    @abstractmethod
    def _subscribe(self) -> None: ...

    def _on(self, event_type: type[Event], handler: Callable[[Any], Awaitable[None]]) -> None:
        self._subscriptions.append(
            self.bus.subscribe(event_type, handler, name=f"agent:{self.name}")
        )


class SpecialistAgent(Agent):
    """Handles :class:`TaskDispatched` addressed to it, replies with completion.

    Subclasses implement :meth:`handle`; exceptions are isolated into a failed
    :class:`TaskCompleted` so one agent's error never breaks the turn.
    """

    def _subscribe(self) -> None:
        self._on(TaskDispatched, self._handle_dispatch)

    async def _handle_dispatch(self, event: TaskDispatched) -> None:
        if event.agent != self.name:
            return
        try:
            output = await self.handle(event.instruction, dict(event.context), event.turn_id)
            ok = True
        except ProviderError as exc:
            # The user hears/reads this text - a raw provider blob (giant JSON
            # rate-limit payloads etc.) is useless spoken aloud. Full detail
            # is in the log.
            logger.opt(exception=True).error("Agent '{}' provider failure", self.name)
            output = _friendly_provider_failure(exc)
            ok = False
        except Exception as exc:
            logger.opt(exception=True).error("Agent '{}' failed on a task", self.name)
            output = f"[{self.name}] error: {exc}"
            ok = False
        await self.bus.publish(
            TaskCompleted(
                turn_id=event.turn_id,
                task_id=event.task_id,
                agent=self.name,
                output=output,
                ok=ok,
            )
        )

    @abstractmethod
    async def handle(self, instruction: str, context: dict[str, Any], turn_id: str) -> str:
        """Do the specialist's work and return a user-readable result."""
