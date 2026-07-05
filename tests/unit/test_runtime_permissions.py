"""Tests for the fail-closed permission manager."""

from atlas.execution.actions import Action
from atlas.execution.context import ActionContext
from atlas.execution.permissions import PermissionClass, PermissionDecision
from atlas.execution.policies import PolicyEffect, PolicyRule
from atlas.runtime.capabilities import AtlasCapabilityRegistry
from atlas.runtime.permissions import AtlasPermissionManager
from atlas.runtime.policies import AtlasPolicyEngine
from tests.unit.conftest import COPY_MODERATE, DELETE_DANGEROUS, ECHO_SAFE, EchoExecutor


def _manager(rules: list[PolicyRule] | None = None) -> AtlasPermissionManager:
    registry = AtlasCapabilityRegistry()
    for descriptor in (ECHO_SAFE, COPY_MODERATE, DELETE_DANGEROUS):
        registry.bind(descriptor, EchoExecutor(), provider_id="test")
    return AtlasPermissionManager(registry, AtlasPolicyEngine(rules or []))


async def test_safe_capability_is_allowed_silently() -> None:
    verdict = await _manager().evaluate(Action(type="test.echo"), ActionContext())
    assert verdict.decision is PermissionDecision.ALLOW
    assert verdict.classification is PermissionClass.SAFE


async def test_moderate_and_dangerous_require_confirmation() -> None:
    manager = _manager()
    for action_type, expected in (
        ("filesystem.copy", PermissionClass.MODERATE),
        ("filesystem.delete", PermissionClass.DANGEROUS),
    ):
        verdict = await manager.evaluate(Action(type=action_type), ActionContext())
        assert verdict.decision is PermissionDecision.CONFIRM
        assert verdict.classification is expected


async def test_unknown_capability_denied_fail_closed() -> None:
    verdict = await _manager().evaluate(Action(type="ghost.capability"), ActionContext())
    assert verdict.decision is PermissionDecision.DENY
    assert "not available" in verdict.reason


async def test_requested_permission_can_only_tighten() -> None:
    manager = _manager()
    tightened = await manager.evaluate(
        Action(type="test.echo", requested_permission=PermissionClass.DANGEROUS),
        ActionContext(),
    )
    assert tightened.classification is PermissionClass.DANGEROUS
    assert tightened.decision is PermissionDecision.CONFIRM

    relaxed_attempt = await manager.evaluate(
        Action(type="filesystem.delete", requested_permission=PermissionClass.SAFE),
        ActionContext(),
    )
    assert relaxed_attempt.classification is PermissionClass.DANGEROUS  # hint ignored


async def test_explicit_confirmation_request_forces_confirm_on_safe() -> None:
    verdict = await _manager().evaluate(
        Action(type="test.echo", confirmation_required=True), ActionContext()
    )
    assert verdict.decision is PermissionDecision.CONFIRM


async def test_policy_deny_wins() -> None:
    manager = _manager(
        [
            PolicyRule(
                rule_id="deny-echo",
                description="deny echo",
                applies_to="test.echo",
                effect=PolicyEffect.DENY,
            )
        ]
    )
    verdict = await manager.evaluate(Action(type="test.echo"), ActionContext())
    assert verdict.decision is PermissionDecision.DENY
    assert "deny-echo" in verdict.applied_rules


async def test_internal_error_denies() -> None:
    class ExplodingPolicies(AtlasPolicyEngine):
        async def apply(self, action: object, context: object, declared: object) -> object:  # type: ignore[override]
            raise RuntimeError("boom")

    registry = AtlasCapabilityRegistry()
    registry.bind(ECHO_SAFE, EchoExecutor(), provider_id="test")
    manager = AtlasPermissionManager(registry, ExplodingPolicies())
    verdict = await manager.evaluate(Action(type="test.echo"), ActionContext())
    assert verdict.decision is PermissionDecision.DENY
    assert "fail closed" in verdict.reason
