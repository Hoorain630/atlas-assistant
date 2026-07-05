"""Execution Gateway contracts — the single door to every side effect.

Structural security invariant (SDS §6.4): **only the gateway holds executor
references.** The planner, agents, and plugins can produce
:class:`~atlas.execution.actions.Action` objects, but none of them can invoke
an executor directly — there is no other code path to a side effect.

The future implementation's submit path, in order:

    1. verify        (ActionVerifier — deterministic pre-flight)
    2. classify      (CapabilityRegistry declared class + PolicyEngine)
    3. decide        (PermissionManager — fail closed)
    4. confirm       (when required; verdict is hash-bound to the exact action)
    5. snapshot      (undo journal preparation for undoable capabilities)
    6. execute       (the bound ActionExecutor, with timeout + cancellation)
    7. validate      (declared postconditions -> ActionResult.validated)
    8. audit         (AuditLog append; durable before the result is returned)
    9. publish       (execution.* events on the bus)

TODO(next phase): implement alongside the first executable capability —
the gateway must exist *before* anything can be executed, never after.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol, runtime_checkable

if TYPE_CHECKING:
    from atlas.execution.actions import Action
    from atlas.execution.context import ActionContext
    from atlas.execution.registry import CapabilityDescriptor
    from atlas.execution.results import ActionResult


@runtime_checkable
class ActionExecutor(Protocol):
    """Contract a plugin/built-in implements to fulfil one capability.

    Executors are registered with (and only with) the gateway, paired with
    their :class:`~atlas.execution.registry.CapabilityDescriptor`.
    """

    async def execute(self, action: Action, context: ActionContext) -> ActionResult:
        """Perform the capability; must honor cancellation and time bounds."""
        ...


@runtime_checkable
class ExecutionGateway(Protocol):
    """Contract for the mediator between action producers and executors."""

    def bind(self, descriptor: CapabilityDescriptor, executor: ActionExecutor) -> None:
        """Attach an executor to a capability (called by the plugin framework)."""
        ...

    def unbind(self, name: str) -> None:
        """Detach a capability's executor (plugin unload); pending work drains."""
        ...

    async def submit(self, action: Action, context: ActionContext) -> ActionResult:
        """Run the full pipeline documented in the module docstring."""
        ...
