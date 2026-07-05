"""Policy engine: declarative rules that only ever make treatment stricter.

Rules load from YAML (``config/policies/*.yaml``) or are injected directly;
one built-in rule always applies: instructions formed under UNTRUSTED
provenance are escalated, and DANGEROUS-or-stricter ones are denied outright
(prompt-injection defense, SDS §13.7).
"""

from __future__ import annotations

from pathlib import Path

import yaml
from pydantic import ValidationError

from atlas.core.errors import ConfigurationError
from atlas.core.logging import get_logger
from atlas.execution.actions import Action
from atlas.execution.context import ActionContext, TrustLevel
from atlas.execution.permissions import PermissionClass
from atlas.execution.policies import PolicyEffect, PolicyOutcome, PolicyRule

_UNTRUSTED_RULE_ID = "builtin.untrusted-provenance"


def load_policy_rules(path: Path) -> list[PolicyRule]:
    """Load policy rules from a YAML file (a list of rule mappings).

    Raises:
        ConfigurationError: On unreadable YAML or invalid rule definitions.
    """
    if not path.exists():
        return []
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ConfigurationError(f"Malformed policy file {path}: {exc}") from exc
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise ConfigurationError(f"Policy file {path} must contain a YAML list of rules")
    try:
        return [PolicyRule.model_validate(item) for item in raw]
    except ValidationError as exc:
        raise ConfigurationError(f"Invalid policy rule in {path}:\n{exc}") from exc


class AtlasPolicyEngine:
    """Applies policy rules on top of a capability's declared class."""

    def __init__(self, rules: list[PolicyRule] | None = None) -> None:
        """Create the engine with optional declarative ``rules``."""
        self._rules = list(rules or [])
        self._logger = get_logger("runtime.policies")

    @property
    def rules(self) -> list[PolicyRule]:
        """The loaded declarative rules (excluding built-ins)."""
        return list(self._rules)

    async def apply(
        self,
        action: Action,
        context: ActionContext,
        declared: PermissionClass,
    ) -> PolicyOutcome:
        """Evaluate every rule; the strictest combination wins.

        Guarantees: the returned classification is never below ``declared``;
        rules can escalate, force confirmation, or deny — never relax.
        """
        classification = declared
        denied = False
        forced_confirmation = False
        applied: list[str] = []

        if context.trust is TrustLevel.UNTRUSTED:
            applied.append(_UNTRUSTED_RULE_ID)
            if classification.rank >= PermissionClass.DANGEROUS.rank:
                denied = True
            else:
                classification = classification.escalated()
                forced_confirmation = True

        for rule in self._rules:
            if not _matches(rule.applies_to, action.type):
                continue
            applied.append(rule.rule_id)
            if rule.effect is PolicyEffect.DENY:
                denied = True
            elif rule.effect is PolicyEffect.ESCALATE:
                classification = classification.escalated()
            elif rule.effect is PolicyEffect.REQUIRE_CONFIRMATION:
                forced_confirmation = True

        if applied:
            self._logger.debug(
                "Policy outcome for %s: class=%s denied=%s rules=%s",
                action.type,
                classification.value,
                denied,
                applied,
            )
        return PolicyOutcome(
            classification=classification,
            denied=denied,
            forced_confirmation=forced_confirmation,
            applied_rules=tuple(applied),
        )


def _matches(pattern: str, action_type: str) -> bool:
    if pattern == "*" or pattern == action_type:
        return True
    return pattern.endswith(".*") and action_type.startswith(pattern[:-1])
