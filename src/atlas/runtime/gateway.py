"""The Execution Gateway implementation — the only door to side effects.

Pipeline (mandatory, nothing bypasses it):

    validation -> policy evaluation -> permission check -> confirmation
    (if required) -> capability resolution -> execution -> result
    validation -> audit logging -> event publication

Structural enforcement: executors are registered only into the capability
registry owned by this gateway's runtime; no other component receives
executor references, so there is no second code path to an effect.
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from typing import Final
from uuid import uuid4

from atlas.core.logging import get_logger
from atlas.events.bus import EventBus
from atlas.events.envelope import Event, EventPriority
from atlas.execution.actions import Action
from atlas.execution.audit import AuditRecord
from atlas.execution.context import ActionContext
from atlas.execution.gateway import ActionExecutor
from atlas.execution.permissions import (
    PermissionClass,
    PermissionDecision,
    PermissionVerdict,
)
from atlas.execution.registry import CapabilityDescriptor
from atlas.execution.results import ActionResult, ActionStatus
from atlas.runtime.audit import SqliteAuditLog
from atlas.runtime.capabilities import AtlasCapabilityRegistry
from atlas.runtime.confirmation import ConfirmationEngine
from atlas.runtime.permissions import AtlasPermissionManager
from atlas.runtime.verifier import AtlasActionVerifier

TOPIC_INSTRUCTION_CREATED: Final = "execution.instruction.created"
TOPIC_VALIDATION_PASSED: Final = "execution.validation.passed"
TOPIC_VALIDATION_FAILED: Final = "execution.validation.failed"
TOPIC_PERMISSION_GRANTED: Final = "execution.permission.granted"
TOPIC_PERMISSION_DENIED: Final = "execution.permission.denied"
TOPIC_EXECUTION_STARTED: Final = "execution.started"
TOPIC_EXECUTION_COMPLETED: Final = "execution.completed"
TOPIC_EXECUTION_FAILED: Final = "execution.failed"
TOPIC_AUDIT_LOGGED: Final = "execution.audit.logged"


class AtlasExecutionGateway:
    """Mediator between instruction producers and capability executors."""

    def __init__(
        self,
        registry: AtlasCapabilityRegistry,
        verifier: AtlasActionVerifier,
        permissions: AtlasPermissionManager,
        confirmation: ConfirmationEngine,
        audit: SqliteAuditLog,
        bus: EventBus,
        *,
        execution_timeout_seconds: float = 30.0,
    ) -> None:
        """Wire the gateway to every pipeline stage."""
        self._registry = registry
        self._verifier = verifier
        self._permissions = permissions
        self._confirmation = confirmation
        self._audit = audit
        self._bus = bus
        self._timeout = execution_timeout_seconds
        self._logger = get_logger("runtime.gateway")

    # -- ExecutionGateway protocol -------------------------------------------

    def bind(self, descriptor: CapabilityDescriptor, executor: ActionExecutor) -> None:
        """Register an executor for a capability (protocol-compat single-provider)."""
        self._registry.bind(descriptor, executor, provider_id=descriptor.plugin_id or "builtin")

    def unbind(self, name: str) -> None:
        """Remove a capability's bindings."""
        self._registry.unbind(name)

    async def submit(self, action: Action, context: ActionContext) -> ActionResult:
        """Run one instruction through the full mandatory pipeline."""
        await self._publish(TOPIC_INSTRUCTION_CREATED, action, {"action_type": action.type})

        # 1. Validation (deterministic pre-flight)
        report = await self._verifier.verify(action, context)
        if not report.ok:
            errors = "; ".join(issue.message for issue in report.issues)
            await self._publish(TOPIC_VALIDATION_FAILED, action, {"issues": errors})
            return self._finish(action, ActionStatus.FAILED, error=f"validation failed: {errors}")
        await self._publish(TOPIC_VALIDATION_PASSED, action, {})

        # 2+3. Policy evaluation + permission check (fail closed)
        verdict = await self._permissions.evaluate(action, context)
        if verdict.decision is PermissionDecision.DENY:
            await self._publish(
                TOPIC_PERMISSION_DENIED,
                action,
                {"reason": verdict.reason, "classification": verdict.classification.value},
                priority=EventPriority.HIGH,
            )
            result = self._finish(action, ActionStatus.DENIED, error=verdict.reason)
            await self._audit_record(action, context, verdict, result)
            return result

        # 4. Confirmation, when required (hash-bound; anything unclear is NO)
        if verdict.decision is PermissionDecision.CONFIRM:
            approved = await self._confirmation.confirm(
                action, verdict.classification, summary=self._summarize(action)
            )
            if not approved:
                await self._publish(
                    TOPIC_PERMISSION_DENIED,
                    action,
                    {"reason": "confirmation refused or timed out"},
                    priority=EventPriority.HIGH,
                )
                result = self._finish(
                    action, ActionStatus.DENIED, error="confirmation refused or timed out"
                )
                await self._audit_record(action, context, verdict, result)
                return result
        await self._publish(
            TOPIC_PERMISSION_GRANTED,
            action,
            {"classification": verdict.classification.value},
        )

        # 5. Capability resolution — the AI never chose a provider; we do.
        binding = self._registry.resolve(action.type)
        if binding is None or binding.executor is None:
            result = self._finish(
                action,
                ActionStatus.FAILED,
                error=f"capability {action.type!r} became unavailable before execution",
            )
            await self._publish(TOPIC_EXECUTION_FAILED, action, {"error": result.error or ""})
            await self._audit_record(action, context, verdict, result)
            return result

        # 6. Execution (time-bounded, cancellation-aware)
        started_at = datetime.now(UTC)
        await self._publish(
            TOPIC_EXECUTION_STARTED,
            action,
            {"provider": binding.provider_id, "classification": verdict.classification.value},
        )
        try:
            raw = await asyncio.wait_for(
                binding.executor.execute(action, context), timeout=self._timeout
            )
        except TimeoutError:
            result = self._finish(
                action,
                ActionStatus.TIMED_OUT,
                error=f"execution exceeded {self._timeout}s",
                started_at=started_at,
            )
        except asyncio.CancelledError:
            self._logger.info("Execution of %s cancelled", action.type)
            raise
        except Exception as exc:
            self._logger.exception("Executor %s failed for %s", binding.provider_id, action.type)
            result = self._finish(
                action, ActionStatus.FAILED, error=repr(exc), started_at=started_at
            )
        else:
            # 7. Result validation
            result = self._validate_result(action, raw, started_at)

        # 8. Audit logging (durable before the caller sees the result)
        await self._audit_record(action, context, verdict, result)

        # 9. Event publication
        topic = (
            TOPIC_EXECUTION_COMPLETED
            if result.status is ActionStatus.SUCCEEDED
            else TOPIC_EXECUTION_FAILED
        )
        await self._publish(
            topic, action, {"status": result.status.value, "error": result.error or ""}
        )
        return result

    # -- internals -------------------------------------------------------------

    def _validate_result(
        self, action: Action, raw: ActionResult, started_at: datetime
    ) -> ActionResult:
        """Check executor output coherence and stamp validation + timing."""
        if raw.action_id != action.action_id:
            return self._finish(
                action,
                ActionStatus.FAILED,
                error="executor returned a result for a different action",
                started_at=started_at,
            )
        # No declared postconditions exist yet, so the postcondition check is
        # vacuous; success is marked validated on that (documented) basis.
        return raw.model_copy(
            update={
                "validated": raw.status is ActionStatus.SUCCEEDED,
                "started_at": raw.started_at or started_at,
                "finished_at": raw.finished_at or datetime.now(UTC),
            }
        )

    def _finish(
        self,
        action: Action,
        status: ActionStatus,
        *,
        error: str | None = None,
        started_at: datetime | None = None,
    ) -> ActionResult:
        return ActionResult(
            action_id=action.action_id,
            status=status,
            error=error,
            started_at=started_at,
            finished_at=datetime.now(UTC),
        )

    async def _audit_record(
        self,
        action: Action,
        context: ActionContext,
        verdict: PermissionVerdict,
        result: ActionResult,
    ) -> None:
        """Append to the audit store for anything above SAFE (charter FR-S-03)."""
        if verdict.classification is PermissionClass.SAFE:
            return
        record = AuditRecord(
            record_id=uuid4().hex,
            timestamp=datetime.now(UTC),
            correlation_id=action.correlation_id,
            action_id=action.action_id,
            action_type=action.type,
            actor=context.initiated_by,
            classification=verdict.classification,
            decision=verdict.decision,
            status=result.status,
            detail={"source": context.source.value, "applied_rules": list(verdict.applied_rules)},
        )
        await self._audit.append(record)
        await self._publish(TOPIC_AUDIT_LOGGED, action, {"record_id": record.record_id})

    def _summarize(self, action: Action) -> str:
        parameters = ", ".join(f"{key}={value!r}" for key, value in action.parameters.items())
        return f"{action.type}({parameters})"

    async def _publish(
        self,
        topic: str,
        action: Action,
        payload: dict[str, str],
        *,
        priority: EventPriority = EventPriority.NORMAL,
    ) -> None:
        await self._bus.publish(
            Event(
                topic=topic,
                source="runtime.gateway",
                priority=priority,
                correlation_id=action.correlation_id,
                payload={"action_id": action.action_id, **payload},
            )
        )
