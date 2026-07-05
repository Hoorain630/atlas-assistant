"""Tests for the SQLite engine lifecycle and schema bootstrap."""

from pathlib import Path

import pytest

from atlas.config.settings import DatabaseSettings
from atlas.core.errors import DatabaseError
from atlas.database.engine import SCHEMA_VERSION, Database
from atlas.models.health import HealthState


async def test_start_creates_database_and_schema(tmp_path: Path) -> None:
    database = Database(DatabaseSettings(path=tmp_path / "nested" / "atlas.db"))
    await database.start()
    try:
        assert (tmp_path / "nested" / "atlas.db").exists()
        assert database.schema_version() == SCHEMA_VERSION
        assert database.health().state is HealthState.OK
    finally:
        await database.stop()
    assert database.health().state is HealthState.FAILING


async def test_start_is_reentrant_on_existing_database(tmp_path: Path) -> None:
    settings = DatabaseSettings(path=tmp_path / "atlas.db")
    first = Database(settings)
    await first.start()
    await first.stop()
    second = Database(settings)
    await second.start()
    try:
        assert second.schema_version() == SCHEMA_VERSION
    finally:
        await second.stop()


def test_schema_version_requires_connection(tmp_path: Path) -> None:
    database = Database(DatabaseSettings(path=tmp_path / "atlas.db"))
    with pytest.raises(DatabaseError, match="not connected"):
        database.schema_version()


async def test_unopenable_path_raises(tmp_path: Path) -> None:
    blocker = tmp_path / "file"
    blocker.write_text("i am a file, not a directory", encoding="utf-8")
    database = Database(DatabaseSettings(path=blocker / "atlas.db"))
    with pytest.raises((DatabaseError, OSError)):
        await database.start()
