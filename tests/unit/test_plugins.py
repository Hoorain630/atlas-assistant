"""Tests for plugin discovery, manifest validation, and lifecycle."""

from pathlib import Path

import pytest

from atlas.config.settings import PluginSettings
from atlas.core.errors import PluginError
from atlas.events.bus import EventBus
from atlas.events.envelope import Event
from atlas.models.health import HealthState
from atlas.plugins.manager import PluginManager, PluginState

VALID_MANIFEST = """
id: com.example.demo
name: Demo Plugin
version: 1.0.0
entry_point: demo.plugin:DemoPlugin
description: A demo.
permissions: [notifications.send]
capabilities: [demo.say_hello]
"""


@pytest.fixture()
def plugin_dir(tmp_path: Path) -> Path:
    directory = tmp_path / "plugins"
    (directory / "demo").mkdir(parents=True)
    (directory / "demo" / "plugin.yaml").write_text(VALID_MANIFEST, encoding="utf-8")
    return directory


async def _manager(directory: Path, *, autoload: bool = False) -> tuple[PluginManager, EventBus]:
    bus = EventBus()
    await bus.start()
    manager = PluginManager(PluginSettings(directories=[directory], autoload=autoload), bus)
    return manager, bus


async def test_discovery_validates_manifest(plugin_dir: Path) -> None:
    manager, _ = await _manager(plugin_dir)
    await manager.start()
    records = manager.records
    assert len(records) == 1
    assert records[0].state is PluginState.VALIDATED
    assert records[0].manifest is not None
    assert records[0].manifest.id == "com.example.demo"
    assert manager.health().state is HealthState.OK


async def test_invalid_manifest_becomes_failed_record(plugin_dir: Path) -> None:
    (plugin_dir / "broken").mkdir()
    (plugin_dir / "broken" / "plugin.yaml").write_text("name: No Id\n", encoding="utf-8")
    manager, _ = await _manager(plugin_dir)
    await manager.start()
    states = {record.plugin_id: record.state for record in manager.records}
    assert states["com.example.demo"] is PluginState.VALIDATED
    assert states["broken"] is PluginState.FAILED
    assert manager.health().state is HealthState.DEGRADED


async def test_load_and_unload_lifecycle(plugin_dir: Path) -> None:
    manager, bus = await _manager(plugin_dir)
    topics: list[str] = []

    async def listener(event: Event) -> None:
        topics.append(event.topic)

    bus.subscribe("plugin.*", listener)
    await manager.start()
    await manager.load("com.example.demo")
    assert manager.records[0].state is PluginState.ACTIVE
    await manager.unload("com.example.demo")
    assert manager.records[0].state is PluginState.UNLOADED
    assert topics == ["plugin.discovered", "plugin.loaded", "plugin.unloaded"]


async def test_autoload_activates_validated_plugins(plugin_dir: Path) -> None:
    manager, _ = await _manager(plugin_dir, autoload=True)
    await manager.start()
    assert manager.records[0].state is PluginState.ACTIVE
    await manager.stop()
    assert manager.records[0].state is PluginState.UNLOADED


async def test_invalid_transitions_and_unknown_ids(plugin_dir: Path) -> None:
    manager, _ = await _manager(plugin_dir)
    await manager.start()
    with pytest.raises(PluginError, match="cannot unload"):
        await manager.unload("com.example.demo")
    await manager.load("com.example.demo")
    with pytest.raises(PluginError, match="cannot load"):
        await manager.load("com.example.demo")
    with pytest.raises(PluginError, match="Unknown plugin"):
        await manager.load("ghost")


async def test_missing_directory_is_skipped(tmp_path: Path) -> None:
    manager, _ = await _manager(tmp_path / "does-not-exist")
    await manager.start()
    assert manager.records == []
    assert manager.health().state is HealthState.OK
