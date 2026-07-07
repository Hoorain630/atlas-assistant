"""PLUGIN TEMPLATE - copy me to add a new capability to Atlas.

How to add a plugin
===================
1. Copy this file to ``src/assistant/plugins/builtin/<your_name>.py``
   (snake_case module name; anything starting with ``_`` is ignored).
2. Rename the class, fill in ``metadata`` and ``parameters``, implement
   ``execute()``. Keep ``create_plugin()`` at module scope - the loader
   discovers plugins by calling it; there is no registration list to edit.
3. Add ``tests/plugins/test_<your_name>.py`` (see the existing plugin
   tests for the pattern - real tmp DB, no network).
4. Run ``poetry run pytest`` - the loader test will automatically pick
   your plugin up.

Rules of the road
=================
- ``execute()`` returns an LLM-readable string. Expected failures (bad
  input, missing entity) are RETURNED as ``"ERROR: ..."`` so the model can
  react; raising is for bugs (the registry catches, logs, and reports
  those). Never let secrets into the return value - it goes to the LLM.
- ``description`` is prompt engineering: say WHEN to call the tool, not
  just what it does.
- ``parameters`` is standard JSON Schema with ``"type": "object"`` and
  ``"additionalProperties": False``; parse defensively anyway - argument
  values come from a language model.
- Long work must beat ``plugins.execute_timeout_seconds`` (default 30s) or
  be split into start/status actions like the timer plugin.
- Need storage? Add a migration + repository (see the notes plugin);
  plugins never write raw SQL. Need to notify the user asynchronously?
  Publish an event on ``services.bus`` (see the timer plugin).
- Set ``risk="confirm"`` / ``"dangerous"`` for anything with side effects
  beyond the app's own data; the confirmation gate will enforce it.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from assistant.plugins.api import Plugin, PluginMetadata, PluginServices


class MyPlugin:
    """One-line summary of the capability."""

    metadata = PluginMetadata(
        name="my_plugin",  # snake_case, unique
        description=(
            "Describe what this does AND when the model should call it, "
            "e.g. 'Look up X whenever the user asks about Y.'"
        ),
        permissions=(),  # e.g. ("database",), ("network",)
        risk="safe",  # "safe" | "confirm" | "dangerous"
        version="0.1.0",
    )

    parameters: Mapping[str, Any] = {
        "type": "object",
        "properties": {
            "example_argument": {
                "type": "string",
                "description": "What this argument means.",
            },
        },
        "required": ["example_argument"],
        "additionalProperties": False,
    }

    def __init__(self, services: PluginServices) -> None:
        # Keep what you need; constructor injection, no globals.
        self._services = services

    async def execute(self, arguments: Mapping[str, Any]) -> str:
        example_argument = str(arguments.get("example_argument", "")).strip()
        if not example_argument:
            return "ERROR: 'example_argument' is required"
        return f"Did the thing with {example_argument!r}."

    # Optional: release resources on shutdown (cancel tasks, close handles).
    # async def aclose(self) -> None: ...


def create_plugin(services: PluginServices) -> Plugin:
    """The loader's entry point - must exist at module scope."""
    return MyPlugin(services)
