"""Fixtures for end-to-end pipeline integration tests.

Shared fakes live in ``pipeline_fakes.py`` (a uniquely named module) rather
than here, so tests import them by that name and never collide with another
directory's ``conftest``.
"""

from __future__ import annotations

from collections.abc import AsyncIterator

import pytest

from assistant.core.bus import EventBus


@pytest.fixture
async def bus() -> AsyncIterator[EventBus]:
    event_bus = EventBus()
    yield event_bus
    await event_bus.aclose()
