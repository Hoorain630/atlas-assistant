"""Plugin discovery: import every plugin module/package and call its factory.

Two sources participate:
- modules under ``assistant.plugins.builtin`` (the bundled plugins), and
- integration *packages* directly under ``assistant.plugins`` (e.g.
  ``assistant.plugins.spotify``), whose ``__init__`` re-exports
  ``create_plugin``.

Either way a plugin exposes ``create_plugin(services: PluginServices) ->
Plugin``. A source that fails to import, lacks the factory, or returns a
non-plugin is skipped with a log line - one broken plugin never takes down
startup.
"""

from __future__ import annotations

import importlib
import pkgutil

from loguru import logger

from assistant import plugins as plugins_root
from assistant.plugins import builtin
from assistant.plugins.api import Plugin, PluginServices

# plugins.* subpackages that are infrastructure, not integration plugins.
_NON_PLUGIN_PACKAGES = {"builtin"}


def load_builtin_plugins(services: PluginServices) -> list[Plugin]:
    """Instantiate every discoverable plugin, in a stable name order."""
    plugins: list[Plugin] = []

    for module_info in sorted(pkgutil.iter_modules(builtin.__path__), key=lambda m: m.name):
        if module_info.name.startswith("_"):
            continue
        _try_add(f"{builtin.__name__}.{module_info.name}", services, plugins)

    for module_info in sorted(pkgutil.iter_modules(plugins_root.__path__), key=lambda m: m.name):
        if not module_info.ispkg or module_info.name in _NON_PLUGIN_PACKAGES:
            continue
        _try_add(f"{plugins_root.__name__}.{module_info.name}", services, plugins)

    logger.debug("Discovered {} plugins", len(plugins))
    return plugins


def _try_add(qualified: str, services: PluginServices, plugins: list[Plugin]) -> None:
    try:
        module = importlib.import_module(qualified)
    except Exception:
        logger.opt(exception=True).error("Plugin module '{}' failed to import", qualified)
        return

    factory = getattr(module, "create_plugin", None)
    if not callable(factory):
        logger.warning("Plugin module '{}' has no create_plugin(); skipped", qualified)
        return

    try:
        plugin = factory(services)
    except Exception:
        logger.opt(exception=True).error("Plugin factory in '{}' raised", qualified)
        return

    if not isinstance(plugin, Plugin):
        logger.warning(
            "Plugin factory in '{}' returned {!r}, not a Plugin; skipped",
            qualified,
            type(plugin).__name__,
        )
        return
    plugins.append(plugin)
