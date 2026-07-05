"""Audit contracts: tamper-evident record of consequential actions.

Every MODERATE and DANGEROUS action produces an :class:`AuditRecord`
(SAFE actions get lightweight logging via the security log stream).
Records are hash-chained: each carries the hash of its predecessor, so
truncation or tampering is detectable by re-walking the chain.

TODO(next phase): SQLite-backed implementation writing through a
transactional outbox, plus a chain-verification job; records also mirror
to ``logs/security.log`` (already provisioned by the logging system).
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime
from typing import Any, Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict, Field

from atlas.execution.permissions import PermissionClass, PermissionDecision
from atlas.execution.results import ActionStatus


class AuditRecord(BaseModel):
    """One immutable, hash-chain-ready audit entry."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    record_id: str
    timestamp: datetime
    correlation_id: str
    action_id: str
    action_type: str
    actor: str = Field(description="'user', an agent name, or a routine id.")
    classification: PermissionClass
    decision: PermissionDecision
    status: ActionStatus
    detail: Mapping[str, Any] = Field(
        default_factory=dict,
        description="Secret-scrubbed arguments summary, confirmation hash, undo ref.",
    )
    prev_hash: str | None = Field(
        default=None, description="Hash of the previous record (None only for the genesis)."
    )
    record_hash: str | None = Field(
        default=None, description="Hash over this record's canonical serialization."
    )


@runtime_checkable
class AuditLog(Protocol):
    """Contract for the future append-only audit store."""

    async def append(self, record: AuditRecord) -> None:
        """Persist ``record``; must be durable before the action proceeds."""
        ...

    async def verify_chain(self) -> bool:
        """Re-walk the hash chain; False signals tampering or truncation."""
        ...
