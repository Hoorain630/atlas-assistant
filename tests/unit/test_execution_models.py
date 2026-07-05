"""Tests for the Universal Action Model and execution framework contracts."""

import pytest
from pydantic import ValidationError

from atlas.execution import (
    TERMINAL_STATUSES,
    Action,
    ActionContext,
    ActionPriority,
    ActionResult,
    ActionSource,
    ActionStatus,
    CapabilityDescriptor,
    PermissionClass,
    PermissionDecision,
    PermissionVerdict,
    TrustLevel,
)
from atlas.execution.audit import AuditLog, AuditRecord
from atlas.execution.gateway import ActionExecutor, ExecutionGateway
from atlas.execution.permissions import PermissionManager
from atlas.execution.policies import PolicyEffect, PolicyOutcome, PolicyRule
from atlas.execution.registry import CapabilityRegistry
from atlas.execution.verifier import (
    ActionVerifier,
    VerificationIssue,
    VerificationReport,
    VerificationSeverity,
)


class TestAction:
    def test_minimal_action_gets_ids_and_timestamp(self) -> None:
        action = Action(type="open_application", parameters={"name": "spotify"})
        assert action.action_id and action.correlation_id
        assert action.timestamp.tzinfo is not None
        assert action.priority is ActionPriority.NORMAL
        assert action.confirmation_required is None

    def test_action_is_immutable(self) -> None:
        action = Action(type="read_file")
        with pytest.raises(ValidationError):
            action.type = "delete_file"  # type: ignore[misc]

    def test_invalid_type_names_rejected(self) -> None:
        for bad in ("Delete_File", "9start", "rm -rf", "", "dotted..name"):
            with pytest.raises(ValidationError):
                Action(type=bad)

    def test_namespaced_types_accepted(self) -> None:
        assert Action(type="spotify.play").type == "spotify.play"

    def test_unknown_fields_rejected(self) -> None:
        with pytest.raises(ValidationError):
            Action(type="read_file", python_code="os.remove('x')")  # type: ignore[call-arg]

    def test_dsl_examples_validate(self) -> None:
        examples = [
            {"type": "open_application", "parameters": {"name": "chrome"}},
            {"type": "launch_browser", "parameters": {"url": "https://example.com"}},
            {"type": "read_file", "parameters": {"path": "C:/notes/todo.md"}},
            {
                "type": "delete_file",
                "parameters": {"path": "C:/old/report.docx"},
                "confirmation_required": True,
                "requested_permission": "dangerous",
                "priority": ActionPriority.HIGH,
            },
            {"type": "rename_file", "parameters": {"path": "a.txt", "new_name": "b.txt"}},
            {"type": "run_workflow", "parameters": {"name": "study-mode"}},
            {"type": "send_email", "parameters": {"to": "x@y.com", "subject": "Hi"}},
        ]
        for payload in examples:
            action = Action.model_validate(payload)
            assert action.action_id

    def test_json_schema_exports_dsl_contract(self) -> None:
        schema = Action.model_json_schema()
        for field in (
            "type",
            "parameters",
            "confirmation_required",
            "requested_permission",
            "metadata",
            "correlation_id",
            "timestamp",
            "priority",
        ):
            assert field in schema["properties"]
        assert schema["additionalProperties"] is False


class TestContextAndResults:
    def test_context_defaults(self) -> None:
        context = ActionContext()
        assert context.source is ActionSource.TEXT
        assert context.trust is TrustLevel.TRUSTED
        assert context.profile == "default"

    def test_context_untrusted_provenance(self) -> None:
        context = ActionContext(source=ActionSource.AGENT, trust=TrustLevel.UNTRUSTED)
        assert context.trust is TrustLevel.UNTRUSTED

    def test_result_defaults_are_unvalidated(self) -> None:
        result = ActionResult(action_id="a1", status=ActionStatus.SUCCEEDED)
        assert result.validated is False
        assert result.undo_token is None

    def test_terminal_statuses(self) -> None:
        assert ActionStatus.SUCCEEDED in TERMINAL_STATUSES
        assert ActionStatus.DENIED in TERMINAL_STATUSES
        assert ActionStatus.RUNNING not in TERMINAL_STATUSES
        assert ActionStatus.AWAITING_CONFIRMATION not in TERMINAL_STATUSES


class TestPermissions:
    def test_escalation_is_monotonic_and_capped(self) -> None:
        assert PermissionClass.SAFE.escalated() is PermissionClass.MODERATE
        assert PermissionClass.MODERATE.escalated() is PermissionClass.DANGEROUS
        assert PermissionClass.DANGEROUS.escalated() is PermissionClass.DANGEROUS

    def test_verdict_model(self) -> None:
        verdict = PermissionVerdict(
            action_id="a1",
            classification=PermissionClass.DANGEROUS,
            decision=PermissionDecision.CONFIRM,
            applied_rules=("untrusted-provenance",),
        )
        assert verdict.decision is PermissionDecision.CONFIRM
        with pytest.raises(ValidationError):
            verdict.decision = PermissionDecision.ALLOW  # type: ignore[misc]


class TestPolicyAndVerification:
    def test_policy_rule_and_outcome(self) -> None:
        rule = PolicyRule(
            rule_id="batch-size",
            description="Escalate batches touching more than 25 files",
            applies_to="delete_file",
            effect=PolicyEffect.ESCALATE,
        )
        outcome = PolicyOutcome(
            classification=PermissionClass.DANGEROUS, applied_rules=(rule.rule_id,)
        )
        assert not outcome.denied

    def test_verification_report_ok_semantics(self) -> None:
        warning = VerificationIssue(
            code="large_batch", message="212 files", severity=VerificationSeverity.WARNING
        )
        error = VerificationIssue(code="unknown_capability", message="no such action")
        assert VerificationReport(action_id="a", issues=(warning,)).ok
        assert not VerificationReport(action_id="a", issues=(warning, error)).ok
        assert VerificationReport(action_id="a").ok


class TestContracts:
    """The framework's Protocols are runtime-checkable and satisfiable."""

    def test_fake_gateway_satisfies_protocols(self) -> None:
        class FakeExecutor:
            async def execute(self, action: Action, context: ActionContext) -> ActionResult:
                return ActionResult(action_id=action.action_id, status=ActionStatus.SUCCEEDED)

        class FakeGateway:
            def bind(self, descriptor: CapabilityDescriptor, executor: ActionExecutor) -> None:
                return None

            def unbind(self, name: str) -> None:
                return None

            async def submit(self, action: Action, context: ActionContext) -> ActionResult:
                return ActionResult(action_id=action.action_id, status=ActionStatus.DENIED)

        assert isinstance(FakeExecutor(), ActionExecutor)
        assert isinstance(FakeGateway(), ExecutionGateway)

    def test_fake_services_satisfy_protocols(self) -> None:
        class FakePermissions:
            async def evaluate(self, action: Action, context: ActionContext) -> PermissionVerdict:
                return PermissionVerdict(
                    action_id=action.action_id,
                    classification=PermissionClass.SAFE,
                    decision=PermissionDecision.DENY,
                )

        class FakeVerifier:
            async def verify(self, action: Action, context: ActionContext) -> VerificationReport:
                return VerificationReport(action_id=action.action_id)

        class FakeAudit:
            async def append(self, record: AuditRecord) -> None:
                return None

            async def verify_chain(self) -> bool:
                return True

        class FakeRegistry:
            def get(self, name: str) -> CapabilityDescriptor | None:
                return None

            def list_all(self) -> list[CapabilityDescriptor]:
                return []

            def register(self, descriptor: CapabilityDescriptor) -> None:
                return None

            def deregister(self, name: str) -> None:
                return None

        assert isinstance(FakePermissions(), PermissionManager)
        assert isinstance(FakeVerifier(), ActionVerifier)
        assert isinstance(FakeAudit(), AuditLog)
        assert isinstance(FakeRegistry(), CapabilityRegistry)

    def test_capability_descriptor_validation(self) -> None:
        descriptor = CapabilityDescriptor(
            name="delete_file",
            description="Move a file to the recycle bin.",
            permission_class=PermissionClass.DANGEROUS,
            undoable=True,
        )
        assert descriptor.idempotent is False
        with pytest.raises(ValidationError):
            CapabilityDescriptor(
                name="Bad Name", description="x", permission_class=PermissionClass.SAFE
            )
