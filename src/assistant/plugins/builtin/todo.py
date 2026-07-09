"""Todo manager plugin (persisted in SQLite)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from assistant.plugins.api import Plugin, PluginMetadata, PluginServices
from assistant.plugins.builtin._tool_base import ToolPlugin, require_int, require_str
from assistant.productivity.store import TodoRepository
from assistant.productivity.timeparse import parse_datetime

_PRIORITIES = {"low", "normal", "high"}


class TodoPlugin(ToolPlugin):
    metadata = PluginMetadata(
        name="todo",
        description=(
            "Manage a todo list. action='add' (text, optional priority low|normal|high, "
            "optional due ISO datetime); 'list' (optional all=true to include done); "
            "'done' (id); 'delete' (id)."
        ),
        permissions=(),
        risk="safe",
    )
    parameters: Mapping[str, Any] = {
        "type": "object",
        "properties": {
            "action": {"type": "string", "enum": ["add", "list", "done", "delete"]},
            "text": {"type": "string"},
            "priority": {"type": "string", "enum": ["low", "normal", "high"]},
            "due": {"type": "string"},
            "id": {"type": "integer"},
            "all": {"type": "boolean"},
        },
        "required": ["action"],
        "additionalProperties": False,
    }

    def __init__(self, repo: TodoRepository) -> None:
        self._repo = repo

    async def _run(self, arguments: Mapping[str, Any]) -> str:
        action = str(arguments.get("action", ""))
        if action == "add":
            priority = str(arguments.get("priority") or "normal")
            if priority not in _PRIORITIES:
                raise ValueError("priority must be low, normal, or high")
            due = parse_datetime(str(arguments["due"])) if arguments.get("due") else None
            todo = await self._repo.add(
                text=require_str(arguments, "text"), priority=priority, due_at=due  # type: ignore[arg-type]
            )
            return f"Added todo #{todo.id}: {todo.text}"
        if action == "list":
            todos = await self._repo.list(include_done=bool(arguments.get("all")))
            if not todos:
                return "Your todo list is empty."
            return "Todos:\n" + "\n".join(
                f"- [{'x' if t.done else ' '}] #{t.id} ({t.priority}) {t.text}"
                + (f" (due {t.due_at:%Y-%m-%d %H:%M})" if t.due_at else "")
                for t in todos
            )
        if action == "done":
            ok = await self._repo.set_done(require_int(arguments, "id"), True)
            return "Marked done." if ok else "No todo with that id."
        if action == "delete":
            ok = await self._repo.delete(require_int(arguments, "id"))
            return "Todo deleted." if ok else "No todo with that id."
        return "ERROR: action must be add, list, done, or delete"


def create_plugin(services: PluginServices) -> Plugin:
    return TodoPlugin(TodoRepository(services.db))
