"""Background task manager: supervised, cancellable async work.

Long-running or fire-and-forget work (future: memory consolidation,
embedding jobs, schedulers) runs here instead of as loose tasks: named,
tracked, error-isolated (failures become ``system.error`` events, never
silent), and cancelled cleanly at shutdown.
"""

from __future__ import annotations

import asyncio
from collections.abc import Coroutine
from typing import Any

from atlas.core.errors import ExecutionError
from atlas.core.logging import get_logger
from atlas.events.bus import EventBus
from atlas.events.envelope import Event, EventPriority
from atlas.models.health import HealthStatus


class BackgroundTaskManager:
    """Owns every background task in the process."""

    def __init__(self, bus: EventBus) -> None:
        """Wire the manager to the event bus for failure reporting."""
        self._bus = bus
        self._tasks: dict[str, asyncio.Task[None]] = {}
        self._failures = 0
        self._running = False
        self._logger = get_logger("runtime.background")

    @property
    def name(self) -> str:
        """Service identifier."""
        return "runtime.background"

    async def start(self) -> None:
        """Accept task submissions."""
        self._running = True

    async def stop(self) -> None:
        """Cancel all running tasks and wait for them to finish."""
        self._running = False
        tasks = list(self._tasks.values())
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        self._tasks.clear()

    def health(self) -> HealthStatus:
        """OK with task/failure counts; FAILING when not started."""
        if not self._running:
            return HealthStatus.failing("background manager is not running")
        return HealthStatus.ok(f"{len(self._tasks)} task(s) running, {self._failures} failure(s)")

    def spawn(self, task_name: str, coro: Coroutine[Any, Any, None]) -> asyncio.Task[None]:
        """Run ``coro`` as a supervised background task.

        Raises:
            ExecutionError: If the manager is stopped or the name is in use.
        """
        if not self._running:
            coro.close()
            raise ExecutionError("Background task manager is not running")
        if task_name in self._tasks:
            coro.close()
            raise ExecutionError(f"Background task {task_name!r} is already running")
        task = asyncio.create_task(coro, name=task_name)
        self._tasks[task_name] = task
        task.add_done_callback(lambda finished: self._on_done(task_name, finished))
        self._logger.debug("Background task %s started", task_name)
        return task

    async def cancel(self, task_name: str) -> bool:
        """Cancel one task by name; True if it existed."""
        task = self._tasks.get(task_name)
        if task is None:
            return False
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        return True

    @property
    def running_tasks(self) -> list[str]:
        """Names of currently running tasks."""
        return list(self._tasks)

    def _on_done(self, task_name: str, task: asyncio.Task[None]) -> None:
        self._tasks.pop(task_name, None)
        if task.cancelled():
            self._logger.debug("Background task %s cancelled", task_name)
            return
        exception = task.exception()
        if exception is None:
            self._logger.debug("Background task %s completed", task_name)
            return
        self._failures += 1
        self._logger.error("Background task %s failed", task_name, exc_info=exception)
        if self._running:
            self._bus.emit(
                Event(
                    topic="system.error",
                    source=self.name,
                    priority=EventPriority.HIGH,
                    payload={"task": task_name, "error": repr(exception)},
                )
            )
