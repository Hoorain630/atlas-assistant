"""Capability registry contracts: what can be executed, declared up front.

A capability is the *only* unit of executable functionality in Atlas. Plugins
register descriptors; the planner's tool surface, the verifier's argument
checks, and the permission manager's classification all read from here.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any, Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict, Field

from atlas.execution.actions import ACTION_TYPE_PATTERN
from atlas.execution.permissions import PermissionClass


class CapabilityDescriptor(BaseModel):
    """Declared contract of one executable capability.

    The ``permission_class`` here is authoritative — it is set by the plugin
    author, reviewed at plugin install, and can only be *escalated* by policy
    rules at runtime, never relaxed.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str = Field(pattern=ACTION_TYPE_PATTERN, description="Action type this fulfils.")
    description: str = Field(
        min_length=1,
        description="LLM-facing description; becomes the tool description for AI providers.",
    )
    parameters_schema: Mapping[str, Any] = Field(
        default_factory=dict, description="JSON Schema for Action.parameters."
    )
    permission_class: PermissionClass
    idempotent: bool = Field(
        default=False, description="Safe to retry automatically on transient failure."
    )
    undoable: bool = Field(default=False, description="Execution produces an undo-journal entry.")
    plugin_id: str | None = Field(
        default=None, description="Owning plugin (None for built-in capabilities)."
    )
    tags: tuple[str, ...] = Field(
        default_factory=tuple, description="Grouping for tool-surface filtering (SDS §28)."
    )


@runtime_checkable
class CapabilityRegistry(Protocol):
    """Contract for the future capability registry service.

    TODO(next phase): in-memory implementation fed by the plugin manager;
    registration/deregistration must be dynamic (hot plugin load/unload
    changes the planner's tool surface immediately).
    """

    def get(self, name: str) -> CapabilityDescriptor | None:
        """Return the descriptor for ``name``, or None if unregistered."""
        ...

    def list_all(self) -> Sequence[CapabilityDescriptor]:
        """Return all registered descriptors (diagnostics, tool-surface building)."""
        ...

    def register(self, descriptor: CapabilityDescriptor) -> None:
        """Add a capability; duplicate names must be rejected."""
        ...

    def deregister(self, name: str) -> None:
        """Remove a capability (plugin unload); unknown names are a no-op."""
        ...
