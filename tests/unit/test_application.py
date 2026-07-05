"""Tests for the application lifecycle: startup, checks, shutdown."""

import asyncio
from pathlib import Path

import pytest

from atlas.config.settings import (
    AtlasSettings,
    DatabaseSettings,
    LoggingSettings,
    PluginSettings,
)
from atlas.core.application import AtlasApplication
from atlas.core.errors import LifecycleError
from atlas.core.health import HealthService
from atlas.events.bus import EventBus
from atlas.models.health import HealthState
from atlas.plugins.manager import PluginManager


@pytest.fixture()
def settings(tmp_path: Path) -> AtlasSettings:
    return AtlasSettings(
        logging=LoggingSettings(directory=tmp_path / "logs", console=False),
        plugins=PluginSettings(directories=[tmp_path / "plugins"]),
        database=DatabaseSettings(path=tmp_path / "data" / "atlas.db"),
    )


async def test_full_startup_and_shutdown(
    settings: AtlasSettings, capsys: pytest.CaptureFixture[str]
) -> None:
    app = AtlasApplication(settings)
    await app.start()
    assert app.is_running
    banner = capsys.readouterr().out
    assert "Core infrastructure initialized" in banner

    health = app.container.resolve(HealthService)
    assert health.overall().state is HealthState.OK
    assert app.container.resolve(EventBus) is app.container.resolve(EventBus)
    assert app.container.resolve(PluginManager).records == []

    await app.stop()
    assert not app.is_running
    await app.stop()  # idempotent


async def test_double_start_rejected(settings: AtlasSettings) -> None:
    app = AtlasApplication(settings)
    await app.start()
    try:
        with pytest.raises(LifecycleError, match="already running"):
            await app.start()
    finally:
        await app.stop()


async def test_request_shutdown_unblocks_wait(settings: AtlasSettings) -> None:
    app = AtlasApplication(settings)
    await app.start()
    try:
        waiter = asyncio.create_task(app.wait_for_shutdown())
        await asyncio.sleep(0)
        assert not waiter.done()
        app.request_shutdown()
        await asyncio.wait_for(waiter, timeout=1)
    finally:
        await app.stop()


async def test_failed_startup_stops_started_services(
    settings: AtlasSettings, tmp_path: Path
) -> None:
    blocker = tmp_path / "data"
    blocker.parent.mkdir(parents=True, exist_ok=True)
    blocker.write_text("not a directory", encoding="utf-8")
    app = AtlasApplication(settings)
    with pytest.raises(Exception):  # noqa: B017 — any startup failure must clean up
        await app.start()
    assert not app.is_running
