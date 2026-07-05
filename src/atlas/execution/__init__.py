"""Execution framework: the single path every future capability flows through.

Architectural invariant (SDS §6.4, charter §9): **nothing executes outside the
Execution Gateway.** AI models never call Python functions — they produce
:class:`~atlas.execution.actions.Action` objects (the Action DSL), which travel
the pipeline: verify -> classify -> permission verdict -> (confirm) -> execute
-> validate -> audit.

This package currently contains interfaces, immutable models, and
documentation only. The pipeline implementation lands with the first
executable capability — never after it.
"""

from atlas.execution.actions import Action, ActionPriority
from atlas.execution.context import ActionContext, ActionSource, TrustLevel
from atlas.execution.permissions import (
    PermissionClass,
    PermissionDecision,
    PermissionVerdict,
)
from atlas.execution.registry import CapabilityDescriptor
from atlas.execution.results import TERMINAL_STATUSES, ActionResult, ActionStatus

__all__ = [
    "TERMINAL_STATUSES",
    "Action",
    "ActionContext",
    "ActionPriority",
    "ActionResult",
    "ActionSource",
    "ActionStatus",
    "CapabilityDescriptor",
    "PermissionClass",
    "PermissionDecision",
    "PermissionVerdict",
    "TrustLevel",
]
