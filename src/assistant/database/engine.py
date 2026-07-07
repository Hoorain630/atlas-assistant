"""Async SQLite engine: one connection, WAL mode, versioned migrations.

The only module that talks to ``aiosqlite`` directly; repositories go
through the helpers here and never import the driver.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import aiosqlite
from loguru import logger

from assistant.core.errors import DatabaseError
from assistant.database.migrations import MIGRATIONS


class Database:
    """Owns the SQLite connection and its schema lifecycle."""

    def __init__(self, path: Path) -> None:
        self._path = path
        self._conn: aiosqlite.Connection | None = None

    @property
    def path(self) -> Path:
        return self._path

    @property
    def conn(self) -> aiosqlite.Connection:
        if self._conn is None:
            raise DatabaseError("database is not open - call open() first")
        return self._conn

    async def open(self) -> None:
        """Connect, set pragmas, and apply pending migrations. Idempotent."""
        if self._conn is not None:
            return
        self._path.parent.mkdir(parents=True, exist_ok=True)
        try:
            conn = await aiosqlite.connect(self._path)
            conn.row_factory = aiosqlite.Row
            await conn.execute("PRAGMA journal_mode = WAL")
            await conn.execute("PRAGMA foreign_keys = ON")
            await conn.execute("PRAGMA busy_timeout = 5000")
        except sqlite3.Error as exc:
            raise DatabaseError(f"cannot open database at {self._path}: {exc}") from exc
        self._conn = conn
        await self._migrate()
        logger.debug("Database open at {} (schema v{})", self._path, len(MIGRATIONS))

    async def close(self) -> None:
        """Close the connection. Idempotent."""
        if self._conn is None:
            return
        conn, self._conn = self._conn, None
        await conn.close()
        logger.debug("Database closed")

    async def execute(self, sql: str, params: Sequence[Any] = ()) -> aiosqlite.Cursor:
        """Run one write statement and commit."""
        try:
            cursor = await self.conn.execute(sql, tuple(params))
            await self.conn.commit()
            return cursor
        except sqlite3.Error as exc:
            raise DatabaseError(f"database write failed: {exc}") from exc

    async def fetch_one(self, sql: str, params: Sequence[Any] = ()) -> aiosqlite.Row | None:
        try:
            cursor = await self.conn.execute(sql, tuple(params))
            row = await cursor.fetchone()
            await cursor.close()
            return row
        except sqlite3.Error as exc:
            raise DatabaseError(f"database read failed: {exc}") from exc

    async def fetch_all(self, sql: str, params: Sequence[Any] = ()) -> list[aiosqlite.Row]:
        try:
            cursor = await self.conn.execute(sql, tuple(params))
            rows = await cursor.fetchall()
            await cursor.close()
            return list(rows)
        except sqlite3.Error as exc:
            raise DatabaseError(f"database read failed: {exc}") from exc

    async def _migrate(self) -> None:
        """Bring the schema to the latest version (PRAGMA user_version)."""
        row = await self.fetch_one("PRAGMA user_version")
        current = int(row[0]) if row is not None else 0
        if current > len(MIGRATIONS):
            raise DatabaseError(
                f"database schema v{current} is newer than this build supports "
                f"(v{len(MIGRATIONS)}) - refusing to touch it"
            )
        for version, script in enumerate(MIGRATIONS[current:], start=current + 1):
            logger.info("Applying database migration v{}", version)
            try:
                await self.conn.executescript(script)
                await self.conn.execute(f"PRAGMA user_version = {int(version)}")
                await self.conn.commit()
            except sqlite3.Error as exc:
                raise DatabaseError(f"migration v{version} failed: {exc}") from exc
