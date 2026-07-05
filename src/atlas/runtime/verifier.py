"""Deterministic pre-flight verification of AIS instructions.

No AI, no I/O: an instruction that fails here never reaches the permission
layer. Parameter validation currently covers a pragmatic JSON-Schema subset
(type, required, additionalProperties, enum); full JSON-Schema support can
replace ``_check_parameters`` without touching the contract.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from atlas.execution.actions import Action
from atlas.execution.context import ActionContext
from atlas.execution.verifier import (
    VerificationIssue,
    VerificationReport,
)
from atlas.runtime.capabilities import AtlasCapabilityRegistry

_TYPE_CHECKS: dict[str, tuple[type, ...]] = {
    "string": (str,),
    "integer": (int,),
    "number": (int, float),
    "boolean": (bool,),
    "array": (list, tuple),
    "object": (Mapping,),
}


class AtlasActionVerifier:
    """Verifies instructions against the capability registry's declarations."""

    def __init__(self, registry: AtlasCapabilityRegistry) -> None:
        """Wire the verifier to the registry it validates against."""
        self._registry = registry

    async def verify(self, action: Action, context: ActionContext) -> VerificationReport:
        """Run all pre-flight checks; reports issues instead of raising."""
        issues: list[VerificationIssue] = []
        descriptor = self._registry.get(action.type)
        if descriptor is None:
            issues.append(
                VerificationIssue(
                    code="unknown_capability",
                    message=(
                        f"No enabled provider implements {action.type!r} — the instruction "
                        "cannot execute."
                    ),
                )
            )
        else:
            issues.extend(_check_parameters(descriptor.parameters_schema, action.parameters))
        return VerificationReport(action_id=action.action_id, issues=tuple(issues))


def _check_parameters(
    schema: Mapping[str, Any], parameters: Mapping[str, Any]
) -> list[VerificationIssue]:
    """Validate ``parameters`` against a JSON-Schema subset; empty schema accepts all."""
    issues: list[VerificationIssue] = []
    if not schema:
        return issues

    properties = schema.get("properties", {})
    required = schema.get("required", ())
    if isinstance(required, Sequence):
        for name in required:
            if name not in parameters:
                issues.append(
                    VerificationIssue(
                        code="missing_parameter",
                        message=f"Required parameter {name!r} is missing.",
                        field=str(name),
                    )
                )

    if schema.get("additionalProperties") is False and isinstance(properties, Mapping):
        for name in parameters:
            if name not in properties:
                issues.append(
                    VerificationIssue(
                        code="unexpected_parameter",
                        message=f"Parameter {name!r} is not declared by the capability.",
                        field=str(name),
                    )
                )

    if isinstance(properties, Mapping):
        for name, spec in properties.items():
            if name not in parameters or not isinstance(spec, Mapping):
                continue
            value = parameters[name]
            expected = spec.get("type")
            allowed = _TYPE_CHECKS.get(expected) if isinstance(expected, str) else None
            if allowed is not None:
                # bool is an int subclass; keep integer/number honest.
                bad_bool = isinstance(value, bool) and expected in ("integer", "number")
                if bad_bool or not isinstance(value, allowed):
                    issues.append(
                        VerificationIssue(
                            code="wrong_type",
                            message=f"Parameter {name!r} must be of type {expected}.",
                            field=str(name),
                        )
                    )
                    continue
            enum = spec.get("enum")
            if isinstance(enum, Sequence) and value not in enum:
                issues.append(
                    VerificationIssue(
                        code="invalid_value",
                        message=f"Parameter {name!r} must be one of {list(enum)!r}.",
                        field=str(name),
                    )
                )
    return issues
