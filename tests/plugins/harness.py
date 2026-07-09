"""Shared plugin test harness.

`assert_plugin_contract` runs the baseline every plugin must satisfy, so a new
plugin gets a free contract test the moment it's discovered (see
``test_plugin_contract.py``, which parametrizes this over every registered
plugin). Import and reuse it in a plugin's own test file too.
"""

from __future__ import annotations

import inspect
from typing import Any

from assistant.plugins.api import Plugin

_VALID_RISKS = {"safe", "confirm", "dangerous"}


def assert_metadata(plugin: Plugin) -> None:
    meta = plugin.metadata
    assert isinstance(meta.name, str) and meta.name.strip(), "plugin needs a non-empty name"
    assert meta.name == meta.name.strip().lower(), f"{meta.name!r} should be lowercase/trimmed"
    assert isinstance(meta.description, str) and meta.description.strip(), "needs a description"
    assert isinstance(meta.permissions, tuple), "permissions must be a tuple"
    assert all(isinstance(p, str) for p in meta.permissions), "permissions must be strings"
    assert meta.risk in _VALID_RISKS, f"risk {meta.risk!r} must be one of {_VALID_RISKS}"


def assert_parameters(plugin: Plugin) -> None:
    params = plugin.parameters
    assert isinstance(params, dict), "parameters must be a JSON-schema object"
    assert params.get("type") == "object", "parameters schema type must be 'object'"
    assert isinstance(params.get("properties", {}), dict), "properties must be an object"
    for name in params.get("required", []):
        assert name in params.get("properties", {}), f"required {name!r} not in properties"


async def assert_handles_bad_arguments(plugin: Plugin) -> None:
    """Per the plugin contract, expected failures are returned as strings.

    Calling with empty arguments must not raise (that's reserved for bugs) -
    it should return an ``"ERROR: ..."`` string or a harmless help message.
    """
    assert inspect.iscoroutinefunction(plugin.execute), "execute must be async"
    result = await plugin.execute({})
    assert isinstance(result, str), f"{plugin.metadata.name}.execute must return a str"


async def assert_plugin_contract(plugin: Plugin) -> None:
    """Full baseline: metadata + parameter schema + bad-argument handling."""
    assert_metadata(plugin)
    assert_parameters(plugin)
    await assert_handles_bad_arguments(plugin)


def risk_for_is_fail_closed(plugin: Any) -> bool:
    """If a plugin exposes per-action ``risk_for``, a bad call must not crash."""
    risk_for = getattr(plugin, "risk_for", None)
    if risk_for is None:
        return True
    try:
        return risk_for({}) in _VALID_RISKS
    except Exception:
        return False
