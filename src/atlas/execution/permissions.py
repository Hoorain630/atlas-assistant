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
    """Severity classification of an action (charter §9.1).

    Aliases: ``CONFIRMATION_REQUIRED`` is the runtime-facing name for
    ``MODERATE`` and ``HIGH_RISK`` for ``DANGEROUS`` — same members, both
    spellings are valid everywhere.
    """

    SAFE = "safe"
    """Executes silently, lightweight audit. E.g. open app, read file, search."""

    MODERATE = "moderate"
    """Single confirmation (or standing grant). E.g. move file, send email."""

    CONFIRMATION_REQUIRED = "moderate"
    """Alias of MODERATE."""

    DANGEROUS = "dangerous"
    """Explicit confirmation naming exact targets; never auto-granted.
    E.g. delete, shutdown, shell, install."""

    HIGH_RISK = "dangerous"
    """Alias of DANGEROUS."""

    CRITICAL = "critical"
    """Strictest tier: admin elevation, registry edits, irreversible system
    changes. Declaration-only — policy escalation caps at DANGEROUS and can
    never *create* CRITICAL; a capability must declare it. No standing
    grants, ever."""

    def escalated(self) -> PermissionClass:
        """Return the next-stricter class on the escalation ladder.

        The ladder caps at DANGEROUS: CRITICAL is reserved for explicitly
        declared capabilities and is never reachable via escalation
        (CRITICAL itself escalates to itself).
        """
        if self is PermissionClass.CRITICAL:
            return PermissionClass.CRITICAL
        order = (PermissionClass.SAFE, PermissionClass.MODERATE, PermissionClass.DANGEROUS)
        return order[min(order.index(self) + 1, len(order) - 1)]

    @property
    def rank(self) -> int:
        """Numeric strictness for comparisons (SAFE=0 ... CRITICAL=3)."""
        return _RANK[self]

    @property
    def requires_confirmation(self) -> bool:
        """True for every class above SAFE."""
        return self is not PermissionClass.SAFE


_RANK: dict[PermissionClass, int] = {
    PermissionClass.SAFE: 0,
    PermissionClass.MODERATE: 1,
    PermissionClass.DANGEROUS: 2,
    PermissionClass.CRITICAL: 3,
}


def strictest(first: PermissionClass, second: PermissionClass) -> PermissionClass:
    """Return the stricter of two classes (used to merge declared vs requested)."""
    return first if first.rank >= second.rank else second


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
