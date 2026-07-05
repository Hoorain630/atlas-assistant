"""Verification layer contracts: deterministic pre-flight checks for actions.

Verification is *not* AI. It runs before permission evaluation and rejects
actions that are malformed or nonsensical, so the permission layer and the
user only ever see coherent requests. Planned checks (SDS §11.2 step 5):

* action type resolves to a registered, healthy capability
* parameters validate against the capability's JSON Schema
* referenced resources are sane (paths resolve, app installed, date parses)
* destructive-scope guards (wildcards, batch sizes, protected locations)
* budget and recursion limits
"""

from __future__ import annotations

from enum import StrEnum
from typing import TYPE_CHECKING, Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict, Field

if TYPE_CHECKING:
    from atlas.execution.actions import Action
    from atlas.execution.context import ActionContext


class VerificationSeverity(StrEnum):
    """Severity of a single verification finding."""

    WARNING = "warning"
    """Recorded and surfaced, but does not block execution."""
    ERROR = "error"
    """Blocks the action; it never reaches the permission layer."""


class VerificationIssue(BaseModel):
    """One finding produced while verifying an action."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    code: str = Field(description="Stable machine code, e.g. 'unknown_capability'.")
    message: str
    severity: VerificationSeverity = VerificationSeverity.ERROR
    field: str | None = Field(
        default=None, description="Offending parameter path, when attributable."
    )


class VerificationReport(BaseModel):
    """Aggregate verification outcome for one action."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    action_id: str
    issues: tuple[VerificationIssue, ...] = ()

    @property
    def ok(self) -> bool:
        """True when no ERROR-severity issue is present."""
        return all(issue.severity is not VerificationSeverity.ERROR for issue in self.issues)


@runtime_checkable
class ActionVerifier(Protocol):
    """Contract for the future verification service (deterministic, no I/O to AI)."""

    async def verify(self, action: Action, context: ActionContext) -> VerificationReport:
        """Run all pre-flight checks; never raises for invalid actions — reports."""
        ...
