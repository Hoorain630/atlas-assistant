"""Shared fixtures for plugin tests."""

from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path

import pytest

from assistant.core.bus import EventBus
from assistant.core.config import AppSettings
from assistant.database.engine import Database
from assistant.plugins.api import PluginServices


@pytest.fixture
async def db(tmp_path: Path) -> AsyncIterator[Database]:
    database = Database(tmp_path / "plugins.db")
    await database.open()
    yield database
    await database.close()


@pytest.fixture
async def bus() -> AsyncIterator[EventBus]:
    event_bus = EventBus()
    yield event_bus
    await event_bus.aclose()


@pytest.fixture
def services(db: Database, bus: EventBus) -> PluginServices:
    return PluginServices(settings=AppSettings(), db=db, bus=bus)
