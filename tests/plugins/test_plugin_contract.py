"""Every discovered plugin must satisfy the shared baseline contract.

This parametrization means a newly added plugin is contract-tested for free -
no per-plugin boilerplate required.
"""

from __future__ import annotations

from harness import assert_plugin_contract, risk_for_is_fail_closed

from assistant.plugins.api import PluginServices
from assistant.plugins.loader import load_builtin_plugins
from assistant.productivity.scheduler import shutdown_scheduler


async def test_all_registered_plugins_satisfy_contract(services: PluginServices) -> None:
    try:
        plugins = load_builtin_plugins(services)
        assert len(plugins) >= 30, f"expected the full plugin set, discovered {len(plugins)}"

        failures: list[str] = []
        for plugin in plugins:
            name = plugin.metadata.name
            try:
                await assert_plugin_contract(plugin)
            except AssertionError as exc:
                failures.append(f"{name}: {exc}")
            if not risk_for_is_fail_closed(plugin):
                failures.append(f"{name}: risk_for is not fail-closed on bad input")

        assert not failures, "Plugin contract violations:\n" + "\n".join(failures)
    finally:
        await shutdown_scheduler()  # reset the process-wide scheduler singleton


async def test_plugin_names_are_unique(services: PluginServices) -> None:
    try:
        names = [p.metadata.name for p in load_builtin_plugins(services)]
        assert len(names) == len(set(names)), f"duplicate plugin names: {names}"
    finally:
        await shutdown_scheduler()
