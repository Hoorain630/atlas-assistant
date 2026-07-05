"""Runtime & Execution Core: the secure platform every feature runs on.

This package holds the production implementations of the contracts defined
in ``atlas.execution``:

    * :class:`~atlas.runtime.capabilities.AtlasCapabilityRegistry` — multi-provider
      capability registry (discovery, versioning, enable/disable, resolution)
    * :class:`~atlas.runtime.verifier.AtlasActionVerifier` — deterministic pre-flight
    * :class:`~atlas.runtime.policies.AtlasPolicyEngine` — declarative escalation rules
    * :class:`~atlas.runtime.permissions.AtlasPermissionManager` — fail-closed verdicts
    * :class:`~atlas.runtime.confirmation.ConfirmationEngine` — interface-independent,
      hash-bound confirmations (CLI provider included for testing)
    * :class:`~atlas.runtime.audit.SqliteAuditLog` — append-only, hash-chained audit
    * :class:`~atlas.runtime.gateway.AtlasExecutionGateway` — the only door to effects
    * :class:`~atlas.runtime.background.BackgroundTaskManager` — supervised async tasks
    * :class:`~atlas.runtime.manager.AtlasRuntime` — the facade wiring it all together

Mandatory flow (nothing bypasses it — executors are reachable only through
the gateway): AIS instruction -> validation -> policy -> permission ->
confirmation -> gateway -> capability resolution -> execution -> result
validation -> audit -> events.
"""

from atlas.runtime.background import BackgroundTaskManager
from atlas.runtime.capabilities import AtlasCapabilityRegistry, CapabilityBinding
from atlas.runtime.gateway import AtlasExecutionGateway
from atlas.runtime.manager import AtlasRuntime

__all__ = [
    "AtlasCapabilityRegistry",
    "AtlasExecutionGateway",
    "AtlasRuntime",
    "BackgroundTaskManager",
    "CapabilityBinding",
]
