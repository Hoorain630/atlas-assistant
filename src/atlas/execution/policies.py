"""Policy contracts: declarative rules that escalate or deny actions.

Policies are data, not code — future rule definitions live under
``config/policies/`` and are reviewable/diffable. Rules may only make an
action's treatment *stricter* (escalate class, force confirmation, deny);
nothing in the policy layer can relax the registry's declared class.

Planned starter rules (SDS §13.2):

* path outside the user profile        -> escalate one class
* batch touching more than N files     -> escalate one class
* action formed from UNTRUSTED context -> escalate; DANGEROUS -> deny
* screen locked                        -> deny anything above SAFE
* shell command containing elevation   -> DANGEROUS regardless of wrapper
"""

from __future__ import annotations

from enum import StrEnum
from typing import TYPE_CHECKING, Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict, Field

from atlas.execution.permissions import PermissionClass

if TYPE_CHECKING:
    from atlas.execution.actions import Action
    from atlas.execution.context import ActionContext


class PolicyEffect(StrEnum):
    """What a matched rule does to an action's treatment."""

    ESCALATE = "escalate"
    REQUIRE_CONFIRMATION = "require_confirmation"
    DENY = "deny"


class PolicyRule(BaseModel):
    """One declarative policy rule (loaded from configuration in a later phase)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    rule_id: str = Field(pattern=r"^[a-z0-9][a-z0-9._-]*$")
    description: str
    applies_to: str = Field(
        default="*", description="Action-type pattern: exact, 'prefix.*', or '*'."
    )
    effect: PolicyEffect
    rationale: str = Field(
        default="", description="Shown to the user when the rule changes an outcome."
    )


class PolicyOutcome(BaseModel):
    """Result of applying all policy rules to one action."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    classification: PermissionClass
    """Final class after escalations (never below the registry's declaration)."""
    denied: bool = False
    forced_confirmation: bool = False
    applied_rules: tuple[str, ...] = ()


@runtime_checkable
class PolicyEngine(Protocol):
    """Contract for the future policy evaluation service."""

    async def apply(
        self,
        action: Action,
        context: ActionContext,
        declared: PermissionClass,
    ) -> PolicyOutcome:
        """Evaluate every rule against the action; strictest combination wins."""
        ...
