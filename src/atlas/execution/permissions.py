"""Permission model: classes, decisions, verdicts, and the manager contract.

The permission class of a capability is **declared** in the capability
registry (and may only be escalated by policy rules) — it is never decided
by an AI model at runtime.
"""

from __future__ import annotations

from enum import StrEnum
from typing import TYPE_CHECKING, Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict

if TYPE_CHECKING:
    from atlas.execution.actions import Action
    from atlas.execution.context import ActionContext


class PermissionClass(StrEnum):
    """Severity classification of an action (charter §9.1)."""

    SAFE = "safe"
    """Executes silently, lightweight audit. E.g. open app, read file, search."""

    MODERATE = "moderate"
    """Single confirmation (or standing grant). E.g. move file, send email."""

    DANGEROUS = "dangerous"
    """Explicit confirmation naming exact targets; never auto-granted.
    E.g. delete, shutdown, shell, registry, install."""

    def escalated(self) -> PermissionClass:
        """Return the next-stricter class (DANGEROUS escalates to itself)."""
        order = (PermissionClass.SAFE, PermissionClass.MODERATE, PermissionClass.DANGEROUS)
        return order[min(order.index(self) + 1, len(order) - 1)]


class PermissionDecision(StrEnum):
    """Outcome kinds a permission evaluation can produce."""

    ALLOW = "allow"
    CONFIRM = "confirm"
    """Execution may proceed only after an explicit user confirmation bound
    to the exact action arguments (TOCTOU defense, SDS §13.3)."""
    DENY = "deny"


class PermissionVerdict(BaseModel):
    """Immutable result of evaluating one action against the permission model."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    action_id: str
    classification: PermissionClass
    decision: PermissionDecision
    reason: str = ""
    applied_rules: tuple[str, ...] = ()
    """IDs of policy rules that influenced the verdict (for the audit log)."""


@runtime_checkable
class PermissionManager(Protocol):
    """Contract for the future permission-evaluation service.

    Implementations must fail closed: any error or ambiguity yields DENY.
    Evaluation happens at execution time (not plan time) because context —
    trust level, screen state, standing grants — can change in between.
    """

    async def evaluate(self, action: Action, context: ActionContext) -> PermissionVerdict:
        """Classify ``action`` (registry + policy escalators) and decide."""
        ...
