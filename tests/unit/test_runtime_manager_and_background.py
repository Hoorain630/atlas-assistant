"""Tests for the runtime facade, background tasks, and application integration."""

import asyncio
from pathlib import Path

import pytest

from atlas.config.settings import (
    AtlasSettings,
    DatabaseSettings,
    LoggingSettings,
    PluginSettings,
    RuntimeSettings,
)
from atlas.core.application import AtlasApplication
from atlas.core.errors import ExecutionError
from atlas.events.bus import EventBus
from atlas.events.envelope import Event
from atlas.execution.actions import Action
from atlas.execution.context import ActionContext
from atlas.execution.results import ActionStatus
from atlas.models.health import HealthState
from atlas.runtime.background import BackgroundTaskManager
from atlas.runtime.confirmation import CliConfirmationProvider, StaticConfirmationProvider
from atlas.runtime.manager import AtlasRuntime
from tests.unit.conftest import ECHO_SAFE, EchoExecutor


def _settings(tmp_path: Path) -> AtlasSettings:
    return AtlasSettings(
        logging=LoggingSettings(directory=tmp_path / "logs", console=False),
        plugins=PluginSettings(directories=[tmp_path / "plugins"]),
        database=DatabaseSettings(path=tmp_path / "data" / "atlas.db"),
        runtime=RuntimeSettings(policy_file=tmp_path / "policies.yaml"),
    )


class TestAtlasRuntime:
    async def test_lifecycle_and_submit(self, tmp_path: Path, bus: EventBus) -> None:
        runtime = AtlasRuntime(_settings(tmp_path), bus)
        assert runtime.health().state is HealthState.FAILING  # audit not open yet
        await runtime.start()
        try:
            assert runtime.health().state is HealthState.OK
            runtime.capabilities.bind(ECHO_SAFE, EchoExecutor(), provider_id="test")
            result = await runtime.submit(Action(type="test.echo"), ActionContext())
            assert result.status is ActionStatus.SUCCEEDED
        finally:
            await runtime.stop()

    async def test_headless_default_denies_confirmations(
        self, tmp_path: Path, bus: EventBus
    ) -> None:
        from tests.unit.conftest import DELETE_DANGEROUS

        runtime = AtlasRuntime(_settings(tmp_path), bus)
        await runtime.start()
        try:
            runtime.capabilities.bind(DELETE_DANGEROUS, EchoExecutor(), provider_id="test")
            result = await runtime.submit(
                Action(type="filesystem.delete", parameters={"path": "x"}), ActionContext()
            )
            assert result.status is ActionStatus.DENIED  # fail closed without a surface
        finally:
            await runtime.stop()

    def test_provider_selection_from_config(self, tmp_path: Path, bus: EventBus) -> None:
        settings = _settings(tmp_path)
        cli = AtlasRuntime(
            settings.model_copy(update={"runtime": RuntimeSettings(confirmation_provider="cli")}),
            bus,
        )
        assert isinstance(cli._provider_from_config("cli"), CliConfirmationProvider)
        assert isinstance(cli._provider_from_config("deny"), StaticConfirmationProvider)

    async def test_confirmation_provider_override(self, tmp_path: Path, bus: EventBus) -> None:
        from tests.unit.conftest import DELETE_DANGEROUS

        runtime = AtlasRuntime(
            _settings(tmp_path),
            bus,
            confirmation_provider=StaticConfirmationProvider(approved=True),
        )
        await runtime.start()
        try:
            runtime.capabilities.bind(DELETE_DANGEROUS, EchoExecutor(), provider_id="test")
            result = await runtime.submit(
                Action(type="filesystem.delete", parameters={"path": "x"}), ActionContext()
            )
            assert result.status is ActionStatus.SUCCEEDED
        finally:
            await runtime.stop()


class TestBackgroundTaskManager:
    async def test_spawn_and_complete(self, bus: EventBus) -> None:
        manager = BackgroundTaskManager(bus)
        await manager.start()
        done = asyncio.Event()

        async def work() -> None:
            done.set()

        manager.spawn("job", work())
        await asyncio.wait_for(done.wait(), timeout=1)
        await asyncio.sleep(0)  # let the done-callback run
        assert manager.running_tasks == []
        await manager.stop()

    async def test_failure_is_isolated_and_reported(self, bus: EventBus) -> None:
        errors: list[Event] = []

        async def listen(event: Event) -> None:
            errors.append(event)

        bus.subscribe("system.error", listen)
        manager = BackgroundTaskManager(bus)
        await manager.start()

        async def broken() -> None:
            raise RuntimeError("background boom")

        task = manager.spawn("broken", broken())
        await asyncio.gather(task, return_exceptions=True)
        await bus.stop()  # drain emitted error events
        assert any("background boom" in str(e.payload.get("error")) for e in errors)
        assert "0 task(s) running, 1 failure(s)" in manager.health().detail

    async def test_duplicate_names_and_stopped_manager_rejected(self, bus: EventBus) -> None:
        manager = BackgroundTaskManager(bus)
        await manager.start()

        async def wait_forever() -> None:
            await asyncio.Event().wait()

        manager.spawn("job", wait_forever())
        with pytest.raises(ExecutionError, match="already running"):
            manager.spawn("job", wait_forever())
        assert await manager.cancel("job") is True
        assert await manager.cancel("ghost") is False
        await manager.stop()
        assert manager.health().state is HealthState.FAILING
        with pytest.raises(ExecutionError, match="not running"):
            manager.spawn("late", wait_forever())

    async def test_stop_cancels_running_tasks(self, bus: EventBus) -> None:
        manager = BackgroundTaskManager(bus)
        await manager.start()

        async def wait_forever() -> None:
            await asyncio.Event().wait()

        manager.spawn("a", wait_forever())
        manager.spawn("b", wait_forever())
        await manager.stop()
        assert manager.running_tasks == []


class TestApplicationIntegration:
    async def test_runtime_starts_with_the_application(self, tmp_path: Path) -> None:
        app = AtlasApplication(_settings(tmp_path))
        await app.start()
        try:
            runtime = app.container.resolve(AtlasRuntime)
            assert runtime.health().state is HealthState.OK
            assert (tmp_path / "data" / "audit.db").exists()

            background = app.container.resolve(BackgroundTaskManager)
            assert background.health().state is HealthState.OK

            runtime.capabilities.bind(ECHO_SAFE, EchoExecutor(), provider_id="test")
            result = await runtime.submit(
                Action(type="test.echo", parameters={"ping": "pong"}), ActionContext()
            )
            assert result.status is ActionStatus.SUCCEEDED
        finally:
            await app.stop()
        assert runtime.health().state is HealthState.FAILING  # audit closed on shutdown
