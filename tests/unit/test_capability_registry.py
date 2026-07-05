"""Tests for the multi-provider capability registry."""

import pytest

from atlas.core.errors import ExecutionError
from atlas.execution.registry import CapabilityRegistry
from atlas.runtime.capabilities import AtlasCapabilityRegistry
from tests.unit.conftest import COPY_MODERATE, ECHO_SAFE, EchoExecutor


def test_satisfies_capability_registry_protocol() -> None:
    assert isinstance(AtlasCapabilityRegistry(), CapabilityRegistry)


def test_bind_resolve_and_get() -> None:
    registry = AtlasCapabilityRegistry()
    executor = EchoExecutor()
    registry.bind(ECHO_SAFE, executor, provider_id="p1")
    binding = registry.resolve("test.echo")
    assert binding is not None and binding.executor is executor
    descriptor = registry.get("test.echo")
    assert descriptor is not None and descriptor.name == "test.echo"
    assert registry.get("missing.capability") is None


def test_duplicate_provider_rejected() -> None:
    registry = AtlasCapabilityRegistry()
    registry.bind(ECHO_SAFE, EchoExecutor(), provider_id="p1")
    with pytest.raises(ExecutionError, match="already registered"):
        registry.bind(ECHO_SAFE, EchoExecutor(), provider_id="p1")


def test_multi_provider_selection_by_priority_then_version() -> None:
    registry = AtlasCapabilityRegistry()
    low = EchoExecutor()
    high = EchoExecutor()
    newer = EchoExecutor()
    registry.bind(ECHO_SAFE, low, provider_id="low", version="2.0.0", priority=0)
    registry.bind(ECHO_SAFE, high, provider_id="high", version="1.0.0", priority=10)
    binding = registry.resolve("test.echo")
    assert binding is not None and binding.executor is high  # priority wins over version

    registry.bind(ECHO_SAFE, newer, provider_id="newer", version="1.2.0", priority=10)
    binding = registry.resolve("test.echo")
    assert binding is not None and binding.executor is newer  # version breaks priority tie


def test_enable_disable_changes_resolution() -> None:
    registry = AtlasCapabilityRegistry()
    executor = EchoExecutor()
    registry.bind(ECHO_SAFE, executor, provider_id="only")
    registry.set_enabled("test.echo", "only", enabled=False)
    assert registry.resolve("test.echo") is None
    assert registry.get("test.echo") is None  # disabled == unavailable (fail closed)
    registry.set_enabled("test.echo", "only", enabled=True)
    assert registry.resolve("test.echo") is not None
    with pytest.raises(ExecutionError, match="No binding"):
        registry.set_enabled("test.echo", "ghost", enabled=False)


def test_metadata_only_registration_cannot_execute() -> None:
    registry = AtlasCapabilityRegistry()
    registry.register(COPY_MODERATE)  # protocol-compat: descriptor without executor
    assert registry.resolve("filesystem.copy") is None
    assert len(registry.list_all()) == 1


def test_unbind_and_deregister() -> None:
    registry = AtlasCapabilityRegistry()
    registry.bind(ECHO_SAFE, EchoExecutor(), provider_id="p1")
    registry.bind(ECHO_SAFE, EchoExecutor(), provider_id="p2")
    registry.unbind("test.echo", "p1")
    assert len(registry.providers_for("test.echo")) == 1
    registry.deregister("test.echo")
    assert registry.providers_for("test.echo") == []
    registry.deregister("test.echo")  # unknown → no-op
