"""Permission manager: fail-closed verdicts for every instruction.

Decision table (after policy evaluation):

    unknown/disabled capability      -> DENY  (fail closed)
    policy denied                    -> DENY
    SAFE, nothing forcing a confirm  -> ALLOW
    everything else                  -> CONFIRM

The classification fed to policies is the *stricter* of the registry's
declaration and the producer's ``requested_permission`` hint — a producer
can tighten treatment, never relax it. Any internal error yields DENY.
"""

from __future__ import annotations

from atlas.core.logging import get_logger
from atlas.execution.actions import Action
from atlas.execution.context import ActionContext
from atlas.execution.permissions import (
    PermissionClass,
    PermissionDecision,
    PermissionVerdict,
    strictest,
)
from atlas.runtime.capabilities import AtlasCapabilityRegistry
from atlas.runtime.policies import AtlasPolicyEngine


class AtlasPermissionManager:
    """Evaluates instructions against the registry, policies, and hints."""

    def __init__(self, registry: AtlasCapabilityRegistry, policies: AtlasPolicyEngine) -> None:
        """Wire the manager to its registry and policy engine."""
        self._registry = registry
        self._policies = policies
        self._logger = get_logger("runtime.permissions")

    async def evaluate(self, action: Action, context: ActionContext) -> PermissionVerdict:
        """Classify and decide; never raises — errors become DENY."""
        try:
            return await self._evaluate(action, context)
        except Exception:
            self._logger.exception("Permission evaluation failed for %s; denying", action.type)
            return PermissionVerdict(
                action_id=action.action_id,
                classification=PermissionClass.DANGEROUS,
                decision=PermissionDecision.DENY,
                reason="internal permission-evaluation error (fail closed)",
            )

    async def _evaluate(self, action: Action, context: ActionContext) -> PermissionVerdict:
        descriptor = self._registry.get(action.type)
        if descriptor is None:
            return PermissionVerdict(
                action_id=action.action_id,
                classification=PermissionClass.DANGEROUS,
                decision=PermissionDecision.DENY,
                reason=f"capability {action.type!r} is not available",
            )

        declared = descriptor.permission_class
        if action.requested_permission is not None:
            declared = strictest(declared, action.requested_permission)

        outcome = await self._policies.apply(action, context, declared)
        if outcome.denied:
            return PermissionVerdict(
                action_id=action.action_id,
                classification=outcome.classification,
                decision=PermissionDecision.DENY,
                reason="denied by policy",
                applied_rules=outcome.applied_rules,
            )

        needs_confirmation = (
            outcome.classification.requires_confirmation
            or outcome.forced_confirmation
            or action.confirmation_required is True
        )
        return PermissionVerdict(
            action_id=action.action_id,
            classification=outcome.classification,
            decision=(
                PermissionDecision.CONFIRM if needs_confirmation else PermissionDecision.ALLOW
            ),
            reason="" if not outcome.applied_rules else "adjusted by policy",
            applied_rules=outcome.applied_rules,
        )
