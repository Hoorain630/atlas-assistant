"""Minimal typed asynchronous pub/sub event bus.

Contract (see ARCHITECTURE.md section 6):

- Subscribers register an async handler for an :class:`Event` subclass and
  receive every published event that is an instance of that type
  (subclasses included).
- ``publish()`` never blocks the publisher: each subscription owns a bounded
  queue drained by its own task. When a queue is full the *oldest* event is
  dropped and a warning logged - a slow subscriber cannot stall the app.
- A handler exception is caught and logged; it never affects the publisher
  or other subscribers.
- Delivery is FIFO per subscription; there is no ordering guarantee across
  subscriptions, and no delivery guarantee after :meth:`EventBus.aclose`.

The bus is in-process only and must be used from a single event loop.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from typing import Any, TypeVar

from loguru import logger

from assistant.core.errors import EventBusError
from assistant.core.events import Event

E = TypeVar("E", bound=Event)

_DRAIN_TIMEOUT_S = 2.0


class Subscription:
    """Handle for one subscriber. Obtain via :meth:`EventBus.subscribe`."""

    __slots__ = ("event_type", "handler", "name", "queue", "task")

    def __init__(
        self,
        event_type: type[Event],
        handler: Callable[[Any], Awaitable[None]],
        queue: asyncio.Queue[Event],
        name: str,
    ) -> None:
        self.event_type = event_type
        self.handler = handler
        self.queue = queue
        self.name = name
        self.task: asyncio.Task[None] | None = None

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"Subscription({self.name!r}, {self.event_type.__name__})"


class EventBus:
    """In-process async event bus with typed subscriptions."""

    def __init__(self, *, default_queue_size: int = 256) -> None:
        if default_queue_size < 1:
            raise ValueError("default_queue_size must be >= 1")
        self._default_queue_size = default_queue_size
        self._subscriptions: list[Subscription] = []
        self._closed = False

    @property
    def closed(self) -> bool:
        """Whether :meth:`aclose` has been called."""
        return self._closed

    def subscribe(
        self,
        event_type: type[E],
        handler: Callable[[E], Awaitable[None]],
        *,
        queue_size: int | None = None,
        name: str | None = None,
    ) -> Subscription:
        """Register *handler* for events of *event_type* (and its subclasses).

        Must be called from within the running event loop. Returns a
        :class:`Subscription` usable with :meth:`unsubscribe`.

        Raises:
            EventBusError: If the bus has been closed.
            TypeError: If *event_type* is not an :class:`Event` subclass.
        """
        if self._closed:
            raise EventBusError("cannot subscribe on a closed bus")
        if not (isinstance(event_type, type) and issubclass(event_type, Event)):
            raise TypeError(f"event_type must be an Event subclass, got {event_type!r}")

        sub_name = name if name is not None else str(getattr(handler, "__qualname__", handler))
        queue: asyncio.Queue[Event] = asyncio.Queue(maxsize=queue_size or self._default_queue_size)
        subscription = Subscription(event_type, handler, queue, sub_name)
        subscription.task = asyncio.create_task(
            self._drain(subscription), name=f"eventbus:{sub_name}"
        )
        self._subscriptions.append(subscription)
        logger.trace("Subscribed {} to {}", sub_name, event_type.__name__)
        return subscription

    def unsubscribe(self, subscription: Subscription) -> None:
        """Remove a subscription; queued but undelivered events are discarded."""
        try:
            self._subscriptions.remove(subscription)
        except ValueError:
            return  # already removed - unsubscribing twice is harmless
        if subscription.task is not None:
            subscription.task.cancel()

    async def publish(self, event: Event) -> None:
        """Deliver *event* to every matching subscription without blocking.

        Raises:
            EventBusError: If the bus has been closed.
        """
        if self._closed:
            raise EventBusError(f"cannot publish {type(event).__name__} on a closed bus")

        for subscription in list(self._subscriptions):
            if not isinstance(event, subscription.event_type):
                continue
            try:
                subscription.queue.put_nowait(event)
            except asyncio.QueueFull:
                dropped = subscription.queue.get_nowait()
                subscription.queue.task_done()
                subscription.queue.put_nowait(event)
                logger.warning(
                    "Subscriber '{}' is saturated; dropped oldest event {}",
                    subscription.name,
                    type(dropped).__name__,
                )

    async def _drain(self, subscription: Subscription) -> None:
        """Deliver queued events to one handler forever, isolating its errors."""
        while True:
            event = await subscription.queue.get()
            try:
                await subscription.handler(event)
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.opt(exception=True).error(
                    "Handler '{}' failed on {}", subscription.name, type(event).__name__
                )
            finally:
                subscription.queue.task_done()

    async def aclose(self) -> None:
        """Close the bus: briefly wait for queues to drain, then stop workers.

        Idempotent. After closing, ``publish``/``subscribe`` raise
        :class:`EventBusError`.
        """
        if self._closed:
            return
        self._closed = True

        pending = [sub.queue.join() for sub in self._subscriptions]
        if pending:
            try:
                await asyncio.wait_for(asyncio.gather(*pending), timeout=_DRAIN_TIMEOUT_S)
            except TimeoutError:
                logger.warning(
                    "Event bus closed with undelivered events after {}s", _DRAIN_TIMEOUT_S
                )

        tasks = [sub.task for sub in self._subscriptions if sub.task is not None]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        self._subscriptions.clear()
        logger.trace("Event bus closed")
