"""The Universal Action Model — the Action DSL (charter §9, SDS §11).

AI models never execute Python. They emit :class:`Action` objects: structured,
validated, immutable commands such as ``open_application``, ``read_file``,
``delete_file``, ``run_workflow``, ``send_email``. The JSON Schema for this
model (exported to ``docs/architecture/action-schema.json``) is exactly what
future AI providers receive as their tool/output contract.

The action *vocabulary* is open: valid type names are constrained by pattern
here, and resolved against the capability registry at verification time —
an action whose type has no registered capability is rejected before it ever
reaches the permission layer.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, datetime
from enum import IntEnum
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field

from atlas.execution.permissions import PermissionClass

ACTION_TYPE_PATTERN = r"^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)*$"
"""Valid action types: ``delete_file``, ``run_workflow``, ``spotify.play`` ..."""

AIS_VERSION = 1
"""Current schema version of the Atlas Instruction Set (see atlas.execution.ais)."""


class ActionPriority(IntEnum):
    """Scheduling priority of an action (interactive work outranks background)."""

    LOW = 0
    NORMAL = 10
    HIGH = 20
    CRITICAL = 30


def _new_id() -> str:
    return uuid4().hex


def _utc_now() -> datetime:
    return datetime.now(UTC)


class Action(BaseModel):
    """One structured, immutable command flowing through the execution pipeline.

    Immutability note: the model is frozen (fields cannot be reassigned);
    ``parameters``/``metadata`` mappings are treated as read-only by
    convention and copied defensively by the future gateway before use.
    A confirmed action is hash-bound to these exact contents — mutation
    after confirmation is a rejected TOCTOU attempt, not a feature.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    type: str = Field(
        pattern=ACTION_TYPE_PATTERN,
        description="Capability name to invoke, e.g. 'delete_file' or 'spotify.play'.",
    )
    parameters: Mapping[str, Any] = Field(
        default_factory=dict,
        description="Arguments, validated against the capability's parameter schema.",
    )
    confirmation_required: bool | None = Field(
        default=None,
        description=(
            "Explicit confirmation request. None (default) derives the requirement "
            "from the permission class; True forces confirmation; False can NEVER "
            "downgrade — the permission layer ignores it for MODERATE/DANGEROUS."
        ),
    )
    requested_permission: PermissionClass | None = Field(
        default=None,
        description=(
            "Producer's declared expectation of severity. Informational only: the "
            "authoritative class always comes from the registry plus policy "
            "escalators, and may only be stricter than this hint."
        ),
    )
    metadata: Mapping[str, Any] = Field(
        default_factory=dict,
        description="Producer annotations (agent name, plan step id, reasoning ref).",
    )
    correlation_id: str = Field(
        default_factory=_new_id,
        description="Groups all actions/events of one user interaction or task tree.",
    )
    action_id: str = Field(default_factory=_new_id, description="Unique id of this action.")
    timestamp: datetime = Field(default_factory=_utc_now, description="UTC creation time.")
    priority: ActionPriority = ActionPriority.NORMAL
    ais_version: int = Field(
        default=AIS_VERSION,
        ge=1,
        description=(
            "Atlas Instruction Set schema version this instruction was produced "
            "against; lets the runtime accept/migrate older instructions safely."
        ),
    )
