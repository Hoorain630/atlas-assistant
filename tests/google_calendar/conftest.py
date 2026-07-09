"""Fixtures for Google Calendar tests.

Shared fakes live in ``gcal_http_fakes.py`` (uniquely named), not here, to
avoid the ``from conftest import`` name clash across test directories.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path

import pytest

from assistant.database.engine import Database


@pytest.fixture
async def db(tmp_path: Path) -> AsyncIterator[Database]:
    database = Database(tmp_path / "gcal.db")
    await database.open()
    yield database
    await database.close()
