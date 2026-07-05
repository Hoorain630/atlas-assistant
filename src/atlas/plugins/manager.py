"""Plugin manager: discovery, validation, lifecycle state, health.

Foundation scope: the manager discovers ``plugin.yaml`` manifests, validates
them, and tracks the lifecycle state machine. Actually importing and running
plugin code (sandboxed hosts, capability registration, SDK context) is
Phase 2 work — ``load``/``unload`` maintain state and events only.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from atlas.config.settings import PluginSettings
from atlas.core.errors import PluginError
from atlas.core.logging import get_logger
from atlas.events.bus import EventBus
from atlas.events.envelope import Event
from atlas.models.health import HealthStatus
from atlas.plugins.manifest import MANIFEST_FILENAME, PluginManifest, read_manifest


class PluginState(StrEnum):
    """Lifecycle states of a managed plugin (SDS §14.3, foundation subset)."""

    DISCOVERED = "discovered"
    VALIDATED = "validated"
    ACTIVE = "active"
    UNLOADED = "unloaded"
    FAILED = "failed"


@dataclass(slots=True)
class PluginRecord:
    """Tracked state of one discovered plugin."""

    path: Path
    state: PluginState
    manifest: PluginManifest | None = None
    error: str | None = None

    @property
    def plugin_id(self) -> str:
        """Plugin id from the manifest, or the directory name if invalid."""
        return self.manifest.id if self.manifest is not None else self.path.name


class PluginManager:
    """Discovers, validates, and manages the lifecycle of plugins."""

    def __init__(self, settings: PluginSettings, bus: EventBus) -> None:
        """Wire the manager to its configuration and the event bus."""
        self._settings = settings
        self._bus = bus
        self._records: dict[str, PluginRecord] = {}
        self._logger = get_logger("plugins.manager")

    @property
    def name(self) -> str:
        """Service identifier."""
        return "plugins.manager"

    async def start(self) -> None:
        """Discover plugins in all configured directories."""
        await self.discover()
        if self._settings.autoload:
            for record in self._records.values():
                if record.state is PluginState.VALIDATED:
                    await self.load(record.plugin_id)

    async def stop(self) -> None:
        """Unload all active plugins."""
        for record in self._records.values():
            if record.state is PluginState.ACTIVE:
                await self.unload(record.plugin_id)

    def health(self) -> HealthStatus:
        """Degraded if any plugin failed validation/loading; OK otherwise."""
        failed = [r.plugin_id for r in self._records.values() if r.state is PluginState.FAILED]
        if failed:
            return HealthStatus.degraded(f"failed plugin(s): {', '.join(sorted(failed))}")
        return HealthStatus.ok(f"{len(self._records)} plugin(s) tracked")

    @property
    def records(self) -> list[PluginRecord]:
        """Snapshot of all tracked plugin records."""
        return list(self._records.values())

    async def discover(self) -> list[PluginRecord]:
        """Scan configured directories for ``plugin.yaml`` manifests.

        Invalid manifests produce a FAILED record (visible in diagnostics)
        rather than aborting discovery of the remaining plugins.
        """
        for directory in self._settings.directories:
            if not directory.is_dir():
                self._logger.debug("Plugin directory %s does not exist; skipping", directory)
                continue
            for manifest_path in sorted(directory.glob(f"*/{MANIFEST_FILENAME}")):
                await self._register(manifest_path)
        return self.records

    async def load(self, plugin_id: str) -> None:
        """Transition a validated plugin to ACTIVE.

        TODO(Phase 2): import ``manifest.entry_point`` inside an isolated
        plugin host with a scoped SDK context, register declared capabilities
        with the execution gateway, and enforce declared permissions.
        """
        record = self._require(plugin_id)
        if record.state is not PluginState.VALIDATED:
            raise PluginError(f"Plugin {plugin_id!r} cannot load from state {record.state.value}")
        record.state = PluginState.ACTIVE
        self._logger.info("Plugin %s activated (placeholder — no code loaded yet)", plugin_id)
        await self._bus.publish(
            Event(topic="plugin.loaded", source=self.name, payload={"plugin_id": plugin_id})
        )

    async def unload(self, plugin_id: str) -> None:
        """Transition an active plugin to UNLOADED.

        TODO(Phase 2): drain in-flight work, call the plugin's ``stop()``,
        deregister capabilities, and tear down the host if dedicated.
        """
        record = self._require(plugin_id)
        if record.state is not PluginState.ACTIVE:
            raise PluginError(f"Plugin {plugin_id!r} cannot unload from state {record.state.value}")
        record.state = PluginState.UNLOADED
        self._logger.info("Plugin %s unloaded", plugin_id)
        await self._bus.publish(
            Event(topic="plugin.unloaded", source=self.name, payload={"plugin_id": plugin_id})
        )

    async def _register(self, manifest_path: Path) -> None:
        record = PluginRecord(path=manifest_path.parent, state=PluginState.DISCOVERED)
        try:
            record.manifest = read_manifest(manifest_path)
            record.state = PluginState.VALIDATED
        except PluginError as exc:
            record.state = PluginState.FAILED
            record.error = str(exc)
            self._logger.warning("Plugin at %s failed validation: %s", manifest_path.parent, exc)

        plugin_id = record.plugin_id
        if plugin_id in self._records:
            self._logger.warning(
                "Duplicate plugin id %r at %s; keeping the first", plugin_id, manifest_path.parent
            )
            return
        self._records[plugin_id] = record
        await self._bus.publish(
            Event(
                topic="plugin.discovered",
                source=self.name,
                payload={"plugin_id": plugin_id, "state": record.state.value},
            )
        )

    def _require(self, plugin_id: str) -> PluginRecord:
        record = self._records.get(plugin_id)
        if record is None:
            raise PluginError(f"Unknown plugin: {plugin_id!r}")
        return record
