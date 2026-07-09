"""Real data behind the Atlas Home/Calendar/Focus pages.

Reads the productivity repositories (Phase-16), long-term memory, and the
plugin registry off the container - so the widget cards show only real data.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from assistant.core.container import Container
from assistant.productivity.store import (
    CalendarRepository,
    ScheduledRepository,
    TodoRepository,
)


@dataclass(frozen=True)
class HomeSnapshot:
    next_event: str | None
    events_upcoming: int
    calendar_lines: list[str] = field(default_factory=list)
    todo_lines: list[str] = field(default_factory=list)
    reminder_lines: list[str] = field(default_factory=list)
    memory_count: int | None = None  # None = still loading (cold ChromaDB open)
    plugin_count: int = 0
    open_todos: int = 0


class HomeData:
    """Thin async reader for the dashboard cards (keeps the widgets testable)."""

    def __init__(self, container: Container) -> None:
        self._c = container
        self._calendar = CalendarRepository(container.db)
        self._todos = TodoRepository(container.db)
        self._scheduled = ScheduledRepository(container.db)

    async def snapshot(self) -> HomeSnapshot:
        """Fast dashboard data (~10 ms). The long-term memory count is deferred
        to :meth:`memory_count` so a cold ChromaDB open never blocks the cards."""
        events = await self._calendar.upcoming(limit=20)
        todos = await self._todos.list()
        reminders = await self._scheduled.active()
        # None -> "loading"; only 0 when there is no long-term store at all.
        memory = None if self._c.long_term is not None else 0

        calendar_lines = [_event_line(event.start_at, event.title) for event in events[:5]]
        todo_lines = [f"[{todo.priority}]  {todo.text}" for todo in todos[:5]]
        reminder_lines = [
            f"{item.label}  ·  {item.due_at.astimezone():%b %d, %H:%M}" for item in reminders[:5]
        ]
        return HomeSnapshot(
            next_event=calendar_lines[0] if calendar_lines else None,
            events_upcoming=len(events),
            calendar_lines=calendar_lines,
            todo_lines=todo_lines,
            reminder_lines=reminder_lines,
            memory_count=memory,
            plugin_count=len(self._c.plugins.names),
            open_todos=len(todos),
        )

    async def memory_count(self) -> int:
        """Long-term memory item count (may open ChromaDB lazily; can be slow)."""
        if self._c.long_term is None:
            return 0
        return await self._c.long_term.count()

    async def calendar_lines(self, *, limit: int = 25) -> list[str]:
        events = await self._calendar.upcoming(limit=limit)
        return [_event_line(event.start_at, event.title) for event in events]


def _event_line(start: datetime, title: str) -> str:
    return f"{start.astimezone():%a %b %d · %H:%M}   {title}"
