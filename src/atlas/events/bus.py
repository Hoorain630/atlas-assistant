"""In-process asynchronous event bus.

Foundation scope:
    * topic subscription — exact match, trailing wildcard (``plugin.*``), or ``*``
    * async publishing with per-handler **error isolation**: one failing
      subscriber never affects the others or the publisher
    * failed handlers are logged and reported on the configured error topic

Deliberately deferred (contract-compatible): priority queue lanes,
cross-process bridging, dead-letter store, retry policies (SDS §9.4).
"""

from __future__ import annotations

import asyncio
from collections import defaultdict
from collections.abc import Awaitable, Callable
from contextlib import suppress

from atlas.core.errors import EventBusError
from atlas.core.logging import get_logger
from atlas.events.envelope import Event, EventPriority
from atlas.models.health import HealthStatus

Handler = Callable[[Event], Awaitable[None]]


class EventBus:
    """Async pub/sub hub through which all Atlas modules communicate."""

    def __init__(self, *, error_topic: str = "system.error") -> None:
        """Create a stopped bus; call :meth:`start` before publishing."""
        self._subscriptions: dict[str, list[Handler]] = defaultdict(list)
        self._error_topic = error_topic
        self._running = False
        self._background: set[asyncio.Task[None]] = set()
        self._handler_failures = 0
        self._logger = get_logger("events.bus")

    @property
    def name(self) -> str:
        """Service identifier."""
        return "events.bus"

    async def start(self) -> None:
        """Accept publications."""
        self._running = True

    async def stop(self) -> None:
        """Drain fire-and-forget dispatches, then refuse further publications."""
        if self._background:
            await asyncio.gather(*self._background, return_exceptions=True)
        self._background.clear()
        self._running = False

    def health(self) -> HealthStatus:
        """Report bus health including subscription and failure counts."""
        if not self._running:
            return HealthStatus.failing("bus is not running")
        count = sum(len(handlers) for handlers in self._subscriptions.values())
        return HealthStatus.ok(
            f"{count} subscription(s), {self._handler_failures} handler failure(s)"
        )

    def subscribe(self, topic: str, handler: Handler) -> Callable[[], None]:
        """Register ``handler`` for ``topic``; returns an unsubscribe callable.

        ``topic`` may be exact (``plugin.loaded``), a trailing wildcard
        (``plugin.*``), or ``*`` for all events.
        """
        self._subscriptions[topic].append(handler)

        def _unsubscribe() -> None:
            with suppress(ValueError):
                self._subscriptions[topic].remove(handler)

        return _unsubscribe

    async def publish(self, event: Event) -> None:
        """Dispatch ``event`` to all matching handlers and await completion.

        Handler exceptions are isolated: logged, counted, and reported on the
        error topic — never raised to the publisher.

        Raises:
            EventBusError: If the bus has not been started.
        """
        if not self._running:
            raise EventBusError(f"Cannot publish {event.topic!r}: event bus is not running")
        handlers = self._handlers_for(event.topic)
        if handlers:
            await asyncio.gather(*(self._dispatch(handler, event) for handler in handlers))

    def emit(self, event: Event) -> None:
        """Fire-and-forget publish for callers that cannot await."""
        task = asyncio.ensure_future(self.publish(event))
        self._background.add(task)
        task.add_done_callback(self._background.discard)

    async def _dispatch(self, handler: Handler, event: Event) -> None:
        try:
            await handler(event)
        except Exception as exc:
            self._handler_failures += 1
            self._logger.exception(
                "Handler %r failed for topic %s (event %s)",
                handler,
                event.topic,
                event.event_id,
            )
            if event.topic != self._error_topic:
                await self.publish(
                    Event(
                        topic=self._error_topic,
                        source=self.name,
                        priority=EventPriority.HIGH,
                        correlation_id=event.correlation_id,
                        payload={
                            "failed_topic": event.topic,
                            "failed_event_id": event.event_id,
                            "error": repr(exc),
                        },
                    )
                )

    def _handlers_for(self, topic: str) -> list[Handler]:
        matched: list[Handler] = []
        for pattern, handlers in self._subscriptions.items():
            if self._matches(pattern, topic):
                matched.extend(handlers)
        return matched

    @staticmethod
    def _matches(pattern: str, topic: str) -> bool:
        if pattern == "*" or pattern == topic:
            return True
        return pattern.endswith(".*") and topic.startswith(pattern[:-1])
