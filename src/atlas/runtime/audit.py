"""Append-only, hash-chained audit log backed by its own SQLite database.

Every record's hash covers its canonical serialization plus the previous
record's hash — truncating, editing, or reordering the log breaks the chain
and is detected by :meth:`SqliteAuditLog.verify_chain`. Records also mirror
to the ``security`` log stream provisioned by the logging system.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import sqlite3
from pathlib import Path

from atlas.core.errors import DatabaseError
from atlas.core.logging import LogStream, get_logger, get_stream_logger
from atlas.execution.audit import AuditRecord
from atlas.models.health import HealthStatus

_GENESIS = "genesis"


def _canonical(record: AuditRecord) -> str:
    payload = record.model_dump(mode="json", exclude={"prev_hash", "record_hash"})
    return json.dumps(payload, sort_keys=True, default=str)


def _chain_hash(prev_hash: str, canonical: str) -> str:
    return hashlib.sha256(f"{prev_hash}:{canonical}".encode()).hexdigest()


class SqliteAuditLog:
    """Durable audit store implementing :class:`atlas.execution.audit.AuditLog`."""

    def __init__(self, path: Path) -> None:
        """Store the database path; the connection opens on :meth:`start`."""
        self._path = path
        self._connection: sqlite3.Connection | None = None
        self._logger = get_logger("runtime.audit")
        self._security_log = get_stream_logger(LogStream.SECURITY)

    @property
    def name(self) -> str:
        """Service identifier."""
        return "runtime.audit"

    async def start(self) -> None:
        """Open the audit database and ensure the schema exists."""
        await asyncio.to_thread(self._connect)

    async def stop(self) -> None:
        """Close the connection."""
        if self._connection is not None:
            await asyncio.to_thread(self._connection.close)
            self._connection = None

    def health(self) -> HealthStatus:
        """OK when the store is open."""
        if self._connection is None:
            return HealthStatus.failing("audit store is not open")
        return HealthStatus.ok(f"audit store open ({self._path})")

    async def append(self, record: AuditRecord) -> None:
        """Chain-hash and durably persist ``record`` (and mirror to security log)."""
        stored = await asyncio.to_thread(self._append_sync, record)
        self._security_log.info(
            "AUDIT %s %s actor=%s class=%s decision=%s status=%s",
            stored.action_type,
            stored.action_id,
            stored.actor,
            stored.classification.value,
            stored.decision.value,
            stored.status.value,
        )

    async def verify_chain(self) -> bool:
        """Re-walk the whole chain; False signals tampering or truncation."""
        return await asyncio.to_thread(self._verify_sync)

    async def records(self, limit: int = 100) -> list[AuditRecord]:
        """Most recent ``limit`` records, newest first (dashboard/diagnostics)."""
        return await asyncio.to_thread(self._records_sync, limit)

    # -- sync internals (run in worker threads) ------------------------------

    def _require_connection(self) -> sqlite3.Connection:
        if self._connection is None:
            raise DatabaseError("Audit store is not open")
        return self._connection

    def _connect(self) -> None:
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            connection = sqlite3.connect(self._path, check_same_thread=False)
            connection.execute("PRAGMA journal_mode=WAL")
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS audit_records (
                    seq INTEGER PRIMARY KEY AUTOINCREMENT,
                    record_id TEXT NOT NULL UNIQUE,
                    canonical TEXT NOT NULL,
                    prev_hash TEXT NOT NULL,
                    record_hash TEXT NOT NULL
                )
                """
            )
            connection.commit()
        except sqlite3.Error as exc:
            raise DatabaseError(f"Cannot open audit store at {self._path}: {exc}") from exc
        self._connection = connection

    def _append_sync(self, record: AuditRecord) -> AuditRecord:
        connection = self._require_connection()
        canonical = _canonical(record)
        row = connection.execute(
            "SELECT record_hash FROM audit_records ORDER BY seq DESC LIMIT 1"
        ).fetchone()
        prev_hash = row[0] if row is not None else _GENESIS
        record_hash = _chain_hash(prev_hash, canonical)
        connection.execute(
            "INSERT INTO audit_records (record_id, canonical, prev_hash, record_hash)"
            " VALUES (?, ?, ?, ?)",
            (record.record_id, canonical, prev_hash, record_hash),
        )
        connection.commit()
        return record.model_copy(update={"prev_hash": prev_hash, "record_hash": record_hash})

    def _verify_sync(self) -> bool:
        connection = self._require_connection()
        prev_hash = _GENESIS
        for canonical, stored_prev, stored_hash in connection.execute(
            "SELECT canonical, prev_hash, record_hash FROM audit_records ORDER BY seq"
        ):
            if stored_prev != prev_hash or _chain_hash(prev_hash, canonical) != stored_hash:
                self._logger.error("Audit chain verification FAILED — tampering detected")
                return False
            prev_hash = stored_hash
        return True

    def _records_sync(self, limit: int) -> list[AuditRecord]:
        connection = self._require_connection()
        rows = connection.execute(
            "SELECT canonical, prev_hash, record_hash FROM audit_records ORDER BY seq DESC LIMIT ?",
            (limit,),
        ).fetchall()
        results: list[AuditRecord] = []
        for canonical, prev_hash, record_hash in rows:
            base = AuditRecord.model_validate(json.loads(canonical))
            results.append(
                base.model_copy(update={"prev_hash": prev_hash, "record_hash": record_hash})
            )
        return results
