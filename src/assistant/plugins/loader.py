"""Plugin discovery: import every builtin module and call its factory.

A module under ``assistant.plugins.builtin`` participates by exposing
``create_plugin(services: PluginServices) -> Plugin``. A module that fails
to import, lacks the factory, or returns a non-plugin is skipped with a
log line - one broken plugin never takes down startup.
"""

from __future__ import annotations

import importlib
import pkgutil

from loguru import logger

from assistant.plugins import builtin
from assistant.plugins.api import Plugin, PluginServices


def load_builtin_plugins(services: PluginServices) -> list[Plugin]:
    """Instantiate every discoverable builtin plugin, in module-name order."""
    plugins: list[Plugin] = []
    for module_info in sorted(pkgutil.iter_modules(builtin.__path__), key=lambda m: m.name):
        if module_info.name.startswith("_"):
            continue
        qualified = f"{builtin.__name__}.{module_info.name}"
        try:
            module = importlib.import_module(qualified)
        except Exception:
            logger.opt(exception=True).error("Plugin module '{}' failed to import", qualified)
            continue

        factory = getattr(module, "create_plugin", None)
        if not callable(factory):
            logger.warning("Plugin module '{}' has no create_plugin(); skipped", qualified)
            continue

        try:
            plugin = factory(services)
        except Exception:
            logger.opt(exception=True).error("Plugin factory in '{}' raised", qualified)
            continue

        if not isinstance(plugin, Plugin):
            logger.warning(
                "Plugin factory in '{}' returned {!r}, not a Plugin; skipped",
                qualified,
                type(plugin).__name__,
            )
            continue
        plugins.append(plugin)

    logger.debug("Discovered {} builtin plugins", len(plugins))
    return plugins
