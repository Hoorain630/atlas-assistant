"""The public plugin API - the only surface plugin code should import.

A plugin is a plain class satisfying :class:`Plugin`; each module under
``assistant.plugins.builtin`` exposes a ``create_plugin(services)`` factory
that the loader calls at startup. See ``PLUGIN_TEMPLATE.py`` at the repo
root for a copy-paste starting point.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any, Literal, Protocol, runtime_checkable

from assistant.core.bus import EventBus
from assistant.core.config import AppSettings
from assistant.database.engine import Database
from assistant.llm.router import ModelRouter

Risk = Literal["safe", "confirm", "dangerous"]
"""How dangerous executing this plugin is.

``safe`` runs freely; ``confirm`` and ``dangerous`` are recorded on every
execution event today and will block on user approval once the
confirmation gate lands (brain phase).
"""


@dataclass(frozen=True, kw_only=True)
class PluginMetadata:
    """What the registry, the LLM, and the audit trail know about a plugin."""

    name: str
    """Tool name exposed to the LLM: snake_case, unique across plugins."""

    description: str
    """The LLM reads this to decide when to call the tool - be prescriptive
    about *when* to use it, not just what it does."""

    permissions: tuple[str, ...] = ()
    """Capability tags the plugin requires, e.g. ``("database",)`` or
    ``("network",)``. Surfaced in logs/events; enforcement comes with the
    permission manager."""

    risk: Risk = "safe"
    version: str = "0.1.0"


@runtime_checkable
class Plugin(Protocol):
    """A callable capability exposed to the LLM as a tool."""

    metadata: PluginMetadata

    parameters: Mapping[str, Any]
    """JSON Schema (``{"type": "object", ...}``) for the tool arguments."""

    async def execute(self, arguments: Mapping[str, Any]) -> str:
        """Run the tool and return an LLM-readable result.

        Expected failures (bad input, missing entity) should be *returned*
        as ``"ERROR: ..."`` strings so the model can react; raising is
        reserved for bugs and is caught by the registry.
        """
        ...

    # Optional (not part of the required Protocol): a plugin whose actions
    # differ in risk MAY implement
    #
    #     def risk_for(self, arguments: Mapping[str, Any]) -> Risk: ...
    #
    # and the registry uses it to gate *this* call instead of the flat
    # ``metadata.risk``. Set ``metadata.risk`` to the plugin's most
    # dangerous action so the fallback still fails closed.


@dataclass(frozen=True, kw_only=True)
class PluginServices:
    """Dependencies handed to plugin factories at load time."""

    settings: AppSettings
    db: Database
    bus: EventBus
    llm: ModelRouter


PluginFactory = Callable[[PluginServices], Plugin]
"""Signature of the ``create_plugin`` function each plugin module exports."""
