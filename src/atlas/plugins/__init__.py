"""Plugin framework: discovery, validation, lifecycle, and health tracking."""

from atlas.plugins.manager import PluginManager, PluginRecord, PluginState
from atlas.plugins.manifest import PluginManifest

__all__ = ["PluginManager", "PluginManifest", "PluginRecord", "PluginState"]
