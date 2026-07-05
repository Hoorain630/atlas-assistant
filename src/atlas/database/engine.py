"""SQLite-backed local store.

Foundation scope: connection lifecycle, WAL mode, and schema-version
bootstrap. Feature schemas (conversation history, user profile, metadata)
arrive with their subsystems in later phases and will migrate through the
``atlas_meta`` schema-version key established here.

ChromaDB (vector memory) is intentionally NOT wired yet — it is a declared
optional dependency (``uv sync --extra vector``) integrated in Phase 2
behind a vector-store interface.
"""

from __future__ import annotations

import asyncio
import sqlite3

from atlas.config.settings import DatabaseSettings
from atlas.core.errors import DatabaseError
from atlas.core.logging import get_logger
from atlas.models.health import HealthStatus

SCHEMA_VERSION = 1


class Database:
    """Owns the SQLite connection and the schema-version bootstrap."""

    def __init__(self, settings: DatabaseSettings) -> None:
        """Store settings; the connection opens on :meth:`start`."""
        self._settings = settings
        self._connection: sqlite3.Connection | None = None
        self._logger = get_logger("database.engine")

    @property
    def name(self) -> str:
        """Service identifier."""
        return "database.engine"

    async def start(self) -> None:
        """Open the database, enable WAL, and ensure the meta schema exists."""
        await asyncio.to_thread(self._connect)
        self._logger.debug("SQLite ready at %s (schema v%s)", self._settings.path, SCHEMA_VERSION)

    async def stop(self) -> None:
        """Close the connection."""
        if self._connection is not None:
            await asyncio.to_thread(self._connection.close)
            self._connection = None

    def health(self) -> HealthStatus:
        """OK when connected, FAILING otherwise."""
        if self._connection is None:
            return HealthStatus.failing("database is not connected")
        return HealthStatus.ok(f"connected ({self._settings.path})")

    def schema_version(self) -> int:
        """Return the schema version recorded in ``atlas_meta``.

        Raises:
            DatabaseError: If the database is not connected.
        """
        if self._connection is None:
            raise DatabaseError("Database is not connected")
        row = self._connection.execute(
            "SELECT value FROM atlas_meta WHERE key = 'schema_version'"
        ).fetchone()
        if row is None:
            raise DatabaseError("Schema version missing from atlas_meta")
        return int(row[0])

    def _connect(self) -> None:
        try:
            self._settings.path.parent.mkdir(parents=True, exist_ok=True)
            connection = sqlite3.connect(self._settings.path, check_same_thread=False)
            connection.execute("PRAGMA journal_mode=WAL")
            connection.execute(
                "CREATE TABLE IF NOT EXISTS atlas_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)"
            )
            connection.execute(
                "INSERT OR IGNORE INTO atlas_meta (key, value) VALUES ('schema_version', ?)",
                (str(SCHEMA_VERSION),),
            )
            connection.commit()
        except sqlite3.Error as exc:
            raise DatabaseError(f"Cannot open database at {self._settings.path}: {exc}") from exc
        self._connection = connection
