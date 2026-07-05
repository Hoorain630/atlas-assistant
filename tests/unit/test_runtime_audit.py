"""Tests for the hash-chained SQLite audit log."""

import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import pytest

from atlas.core.errors import DatabaseError
from atlas.execution.audit import AuditRecord
from atlas.execution.permissions import PermissionClass, PermissionDecision
from atlas.execution.results import ActionStatus
from atlas.models.health import HealthState
from atlas.runtime.audit import SqliteAuditLog


def _record(action_type: str = "filesystem.delete") -> AuditRecord:
    return AuditRecord(
        record_id=uuid4().hex,
        timestamp=datetime.now(UTC),
        correlation_id="corr",
        action_id=uuid4().hex,
        action_type=action_type,
        actor="user",
        classification=PermissionClass.DANGEROUS,
        decision=PermissionDecision.CONFIRM,
        status=ActionStatus.SUCCEEDED,
    )


async def test_append_and_verify_chain(tmp_path: Path) -> None:
    audit = SqliteAuditLog(tmp_path / "audit.db")
    await audit.start()
    try:
        for i in range(5):
            await audit.append(_record(f"cap.a{i}"))
        assert await audit.verify_chain() is True
        records = await audit.records(limit=3)
        assert len(records) == 3
        assert records[0].action_type == "cap.a4"  # newest first
        assert records[0].record_hash and records[0].prev_hash
    finally:
        await audit.stop()
    assert audit.health().state is HealthState.FAILING


async def test_chain_survives_reopen(tmp_path: Path) -> None:
    path = tmp_path / "audit.db"
    first = SqliteAuditLog(path)
    await first.start()
    await first.append(_record())
    await first.stop()

    second = SqliteAuditLog(path)
    await second.start()
    try:
        await second.append(_record())
        assert await second.verify_chain() is True
        assert len(await second.records()) == 2
    finally:
        await second.stop()


async def test_tampering_is_detected(tmp_path: Path) -> None:
    path = tmp_path / "audit.db"
    audit = SqliteAuditLog(path)
    await audit.start()
    await audit.append(_record())
    await audit.append(_record())
    await audit.stop()

    with sqlite3.connect(path) as connection:  # attacker edits a stored record
        connection.execute(
            "UPDATE audit_records SET canonical = replace(canonical, 'user', 'evil') WHERE seq = 1"
        )
        connection.commit()

    reopened = SqliteAuditLog(path)
    await reopened.start()
    try:
        assert await reopened.verify_chain() is False
    finally:
        await reopened.stop()


async def test_operations_require_open_store(tmp_path: Path) -> None:
    audit = SqliteAuditLog(tmp_path / "audit.db")
    with pytest.raises(DatabaseError, match="not open"):
        await audit.append(_record())
