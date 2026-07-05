"""The Runtime Manager: composes and fronts the execution core.

One facade service owns the wiring of registry, verifier, policy engine,
permission manager, confirmation engine, audit store, and gateway — and is
what the rest of Atlas (and future plugins, via the SDK) sees. Producers
call :meth:`AtlasRuntime.submit`; providers register through
:attr:`AtlasRuntime.capabilities` — nobody touches the internals.
"""

from __future__ import annotations

from pathlib import Path

from atlas.config.settings import AtlasSettings
from atlas.core.logging import get_logger
from atlas.events.bus import EventBus
from atlas.execution.actions import Action
from atlas.execution.context import ActionContext
from atlas.execution.results import ActionResult
from atlas.models.health import HealthState, HealthStatus
from atlas.runtime.audit import SqliteAuditLog
from atlas.runtime.capabilities import AtlasCapabilityRegistry
from atlas.runtime.confirmation import (
    CliConfirmationProvider,
    ConfirmationEngine,
    ConfirmationProvider,
    StaticConfirmationProvider,
)
from atlas.runtime.gateway import AtlasExecutionGateway
from atlas.runtime.permissions import AtlasPermissionManager
from atlas.runtime.policies import AtlasPolicyEngine, load_policy_rules
from atlas.runtime.verifier import AtlasActionVerifier


class AtlasRuntime:
    """Composition root and facade of the Runtime & Execution Core."""

    def __init__(
        self,
        settings: AtlasSettings,
        bus: EventBus,
        *,
        confirmation_provider: ConfirmationProvider | None = None,
    ) -> None:
        """Build the execution core from validated settings.

        ``confirmation_provider`` overrides the configured surface (tests,
        future voice/GUI providers register here).
        """
        runtime_settings = settings.runtime
        self._logger = get_logger("runtime.manager")

        self.capabilities = AtlasCapabilityRegistry()
        self._audit = SqliteAuditLog(settings.database.path.with_name("audit.db"))
        policy_rules = load_policy_rules(Path(runtime_settings.policy_file))
        self._policies = AtlasPolicyEngine(policy_rules)
        self._permissions = AtlasPermissionManager(self.capabilities, self._policies)
        self._verifier = AtlasActionVerifier(self.capabilities)

        provider = confirmation_provider or self._provider_from_config(
            runtime_settings.confirmation_provider
        )
        self._confirmation = ConfirmationEngine(
            provider, bus, timeout_seconds=runtime_settings.confirmation_timeout_seconds
        )
        self.gateway = AtlasExecutionGateway(
            registry=self.capabilities,
            verifier=self._verifier,
            permissions=self._permissions,
            confirmation=self._confirmation,
            audit=self._audit,
            bus=bus,
            execution_timeout_seconds=runtime_settings.execution_timeout_seconds,
        )

    @property
    def name(self) -> str:
        """Service identifier."""
        return "runtime.manager"

    @property
    def audit(self) -> SqliteAuditLog:
        """The audit store (read access for diagnostics/dashboard)."""
        return self._audit

    async def start(self) -> None:
        """Open the audit store; the runtime is ready when this returns."""
        await self._audit.start()
        self._logger.info(
            "Runtime ready (%d capability binding(s), %d policy rule(s))",
            len(self.capabilities.list_all()),
            len(self._policies.rules),
        )

    async def stop(self) -> None:
        """Close the audit store."""
        await self._audit.stop()

    def health(self) -> HealthStatus:
        """Aggregate of the audit store plus registry statistics."""
        audit_health = self._audit.health()
        if audit_health.state is not HealthState.OK:
            return audit_health
        return HealthStatus.ok(f"{len(self.capabilities.list_all())} capability binding(s)")

    async def submit(self, action: Action, context: ActionContext) -> ActionResult:
        """Run one AIS instruction through the mandatory execution pipeline."""
        return await self.gateway.submit(action, context)

    @staticmethod
    def _provider_from_config(kind: str) -> ConfirmationProvider:
        if kind == "cli":
            return CliConfirmationProvider()
        # Headless default: fail closed — confirmations are denied until a
        # real surface (voice/GUI) registers a provider.
        return StaticConfirmationProvider(approved=False, responder="headless-default-deny")
