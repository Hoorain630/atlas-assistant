"""Tests for the policy engine and rule loading."""

from pathlib import Path

import pytest

from atlas.core.errors import ConfigurationError
from atlas.execution.actions import Action
from atlas.execution.context import ActionContext, TrustLevel
from atlas.execution.permissions import PermissionClass
from atlas.execution.policies import PolicyEffect, PolicyRule
from atlas.runtime.policies import AtlasPolicyEngine, load_policy_rules


def _rule(rule_id: str, applies_to: str, effect: PolicyEffect) -> PolicyRule:
    return PolicyRule(rule_id=rule_id, description=rule_id, applies_to=applies_to, effect=effect)


async def test_no_rules_returns_declared_class() -> None:
    outcome = await AtlasPolicyEngine().apply(
        Action(type="test.echo"), ActionContext(), PermissionClass.SAFE
    )
    assert outcome.classification is PermissionClass.SAFE
    assert not outcome.denied and not outcome.forced_confirmation
    assert outcome.applied_rules == ()


async def test_untrusted_provenance_escalates_and_forces_confirmation() -> None:
    context = ActionContext(trust=TrustLevel.UNTRUSTED)
    outcome = await AtlasPolicyEngine().apply(
        Action(type="test.echo"), context, PermissionClass.SAFE
    )
    assert outcome.classification is PermissionClass.MODERATE
    assert outcome.forced_confirmation
    assert "builtin.untrusted-provenance" in outcome.applied_rules


async def test_untrusted_provenance_denies_dangerous_and_critical() -> None:
    context = ActionContext(trust=TrustLevel.UNTRUSTED)
    engine = AtlasPolicyEngine()
    for declared in (PermissionClass.DANGEROUS, PermissionClass.CRITICAL):
        outcome = await engine.apply(Action(type="filesystem.delete"), context, declared)
        assert outcome.denied


async def test_rule_matching_and_effects() -> None:
    engine = AtlasPolicyEngine(
        [
            _rule("escalate-fs", "filesystem.*", PolicyEffect.ESCALATE),
            _rule("confirm-all", "*", PolicyEffect.REQUIRE_CONFIRMATION),
            _rule("deny-shell", "system.shell", PolicyEffect.DENY),
            _rule("unrelated", "browser.*", PolicyEffect.DENY),
        ]
    )
    outcome = await engine.apply(
        Action(type="filesystem.copy"), ActionContext(), PermissionClass.SAFE
    )
    assert outcome.classification is PermissionClass.MODERATE  # escalated once
    assert outcome.forced_confirmation
    assert not outcome.denied
    assert outcome.applied_rules == ("escalate-fs", "confirm-all")

    denied = await engine.apply(
        Action(type="system.shell"), ActionContext(), PermissionClass.DANGEROUS
    )
    assert denied.denied


async def test_classification_never_relaxes() -> None:
    engine = AtlasPolicyEngine([_rule("escalate", "*", PolicyEffect.ESCALATE)])
    outcome = await engine.apply(Action(type="x.y"), ActionContext(), PermissionClass.DANGEROUS)
    # Escalation ladder caps at DANGEROUS (CRITICAL is declaration-only).
    assert outcome.classification is PermissionClass.DANGEROUS


class TestRuleLoading:
    def test_missing_file_is_empty(self, tmp_path: Path) -> None:
        assert load_policy_rules(tmp_path / "nope.yaml") == []

    def test_comment_only_file_is_empty(self, tmp_path: Path) -> None:
        path = tmp_path / "rules.yaml"
        path.write_text("# no rules yet\n", encoding="utf-8")
        assert load_policy_rules(path) == []

    def test_valid_rules_load(self, tmp_path: Path) -> None:
        path = tmp_path / "rules.yaml"
        path.write_text(
            "- rule_id: r1\n  description: escalate deletes\n"
            "  applies_to: filesystem.delete\n  effect: escalate\n",
            encoding="utf-8",
        )
        rules = load_policy_rules(path)
        assert len(rules) == 1 and rules[0].effect is PolicyEffect.ESCALATE

    def test_invalid_rules_rejected(self, tmp_path: Path) -> None:
        path = tmp_path / "rules.yaml"
        path.write_text("- rule_id: BAD ID\n  effect: nuke\n", encoding="utf-8")
        with pytest.raises(ConfigurationError, match="Invalid policy rule"):
            load_policy_rules(path)
        path.write_text("not: a list\n", encoding="utf-8")
        with pytest.raises(ConfigurationError, match="YAML list"):
            load_policy_rules(path)
