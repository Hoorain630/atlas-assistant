"""Fires reminders/alarms at their due time and re-arms them across restarts.

A process-wide singleton (shared by the reminders and alarms plugins) so the
persisted schedule is loaded and armed exactly once. While the app runs, each
event gets an asyncio task that sleeps until due and publishes
:class:`ScheduledFired`; daily alarms re-arm for the next day. On startup,
pending events are re-armed and any that came due while offline fire promptly.
"""

from __future__ import annotations

import asyncio
import contextlib
from datetime import UTC, datetime, timedelta

from loguru import logger

from assistant.core.bus import EventBus
from assistant.core.errors import EventBusError
from assistant.database.engine import Database
from assistant.plugins.events import ScheduledFired
from assistant.productivity.models import Recurrence, ScheduledEvent, ScheduleKind
from assistant.productivity.store import ScheduledRepository


def next_daily_occurrence(due_at: datetime, *, now: datetime) -> datetime:
    """Advance a daily time to its next occurrence at or after *now*. Pure."""
    candidate = due_at
    while candidate <= now:
        candidate += timedelta(days=1)
    return candidate


class Scheduler:
    def __init__(self, bus: EventBus, repo: ScheduledRepository) -> None:
        self._bus = bus
        self._repo = repo
        self._tasks: dict[int, asyncio.Task[None]] = {}
        self._load_task: asyncio.Task[None] | None = None
        self._loaded = False

    def begin_loading(self) -> None:
        """Kick off loading persisted events in the background (once)."""
        if self._load_task is None:
            self._load_task = asyncio.ensure_future(self.load_pending())

    async def load_pending(self) -> None:
        """Arm all active persisted events (idempotent)."""
        if self._loaded:
            return
        self._loaded = True
        try:
            events = await self._repo.active()
        except Exception:  # e.g. DB closed during a fast startup->shutdown
            logger.opt(exception=True).debug("Scheduler load_pending skipped")
            return
        for event in events:
            self._arm(event)

    async def add(
        self, *, kind: ScheduleKind, label: str, due_at: datetime, recur: Recurrence = "none"
    ) -> ScheduledEvent:
        event = await self._repo.add(kind=kind, label=label, due_at=due_at, recur=recur)
        self._arm(event)
        return event

    async def active(self, *, kind: ScheduleKind | None = None) -> list[ScheduledEvent]:
        return await self._repo.active(kind=kind)

    async def cancel(self, event_id: int) -> bool:
        task = self._tasks.pop(event_id, None)
        if task is not None:
            task.cancel()
        return await self._repo.delete(event_id)

    def _arm(self, event: ScheduledEvent) -> None:
        if event.id in self._tasks:
            return
        delay = max(0.0, (event.due_at - datetime.now(UTC)).total_seconds())
        self._tasks[event.id] = asyncio.ensure_future(self._run(event, delay))

    async def _run(self, event: ScheduledEvent, delay: float) -> None:
        try:
            await asyncio.sleep(delay)
            with contextlib.suppress(EventBusError):
                await self._bus.publish(ScheduledFired(kind=event.kind, label=event.label))
            if event.recur == "daily":
                nxt = next_daily_occurrence(event.due_at, now=datetime.now(UTC))
                await self._repo.reschedule(event.id, nxt)
                self._tasks.pop(event.id, None)
                self._arm(ScheduledEvent(
                    id=event.id, kind=event.kind, label=event.label, due_at=nxt,
                    recur=event.recur, fired=False, created_at=event.created_at,
                ))
            else:
                await self._repo.mark_fired(event.id)
                self._tasks.pop(event.id, None)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.opt(exception=True).error("Scheduled event {} failed to fire", event.label)

    async def aclose(self) -> None:
        tasks = list(self._tasks.values())
        if self._load_task is not None:
            tasks.append(self._load_task)
        self._tasks, self._load_task = {}, None
        for task in tasks:
            task.cancel()
        for task in tasks:
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await task


_scheduler: Scheduler | None = None


def get_scheduler(bus: EventBus, db: Database) -> Scheduler:
    """Process-wide scheduler singleton; loads pending events on first use."""
    global _scheduler
    if _scheduler is None:
        _scheduler = Scheduler(bus, ScheduledRepository(db))
        _scheduler.begin_loading()
    return _scheduler


async def shutdown_scheduler() -> None:
    global _scheduler
    if _scheduler is not None:
        await _scheduler.aclose()
        _scheduler = None
