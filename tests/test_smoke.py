"""Phase 0 smoke tests: configuration layering, the event bus, and a full boot."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from pathlib import Path

import pytest

from assistant.core.bus import EventBus
from assistant.core.config import load_settings
from assistant.core.container import Container
from assistant.core.errors import ConfigurationError
from assistant.core.events import AppStarted, Event

_CONFIG_YAML = """
active_profile: default
defaults:
  app_name: TestApp
  logging:
    level: INFO
profiles:
  default: {}
  dev:
    debug: true
    logging:
      level: DEBUG
"""


@dataclass(frozen=True, kw_only=True)
class _Ping(Event):
    value: int


def test_settings_profile_merge_and_env_precedence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A profile deep-merges over defaults, and environment variables win over both."""
    config_file = tmp_path / "config.yaml"
    config_file.write_text(_CONFIG_YAML, encoding="utf-8")
    monkeypatch.setenv("ASSISTANT_APP_NAME", "FromEnv")

    settings = load_settings(profile="dev", config_path=config_file)

    assert settings.profile == "dev"
    assert settings.debug is True  # from the dev profile
    assert settings.logging.level == "DEBUG"  # profile overrode defaults
    assert settings.app_name == "FromEnv"  # env overrode YAML


def test_unrelated_dotenv_entries_do_not_break_settings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Provider API keys and other tools' entries in .env must be tolerated."""
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text(
        "SOME_PROVIDER_API_KEY=whatever\nASSISTANT_APP_NAME=FromDotenv\n", encoding="utf-8"
    )
    monkeypatch.delenv("ASSISTANT_APP_NAME", raising=False)

    settings = load_settings()

    assert settings.app_name == "FromDotenv"  # prefixed .env entries still apply


def test_unknown_profile_is_a_configuration_error(tmp_path: Path) -> None:
    config_file = tmp_path / "config.yaml"
    config_file.write_text(_CONFIG_YAML, encoding="utf-8")

    with pytest.raises(ConfigurationError, match="unknown profile"):
        load_settings(profile="nope", config_path=config_file)


async def test_event_bus_typed_roundtrip() -> None:
    """A subscriber receives published events of its type; handler errors are isolated."""
    bus = EventBus()
    received: list[int] = []
    done = asyncio.Event()

    async def exploding_handler(event: _Ping) -> None:
        raise RuntimeError("boom")  # must not affect the other subscriber

    async def handler(event: _Ping) -> None:
        received.append(event.value)
        done.set()

    bus.subscribe(_Ping, exploding_handler)
    bus.subscribe(_Ping, handler)
    await bus.publish(_Ping(value=42))

    await asyncio.wait_for(done.wait(), timeout=1.0)
    assert received == [42]
    await bus.aclose()


async def test_container_boots_and_delivers_app_started(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Full boot in an empty directory: defaults apply, dirs are created, bus works."""
    monkeypatch.chdir(tmp_path)

    container = await Container.create(debug=True)
    got = asyncio.Event()
    seen: list[AppStarted] = []

    async def on_started(event: AppStarted) -> None:
        seen.append(event)
        got.set()

    container.bus.subscribe(AppStarted, on_started)
    await container.bus.publish(AppStarted(profile="default", version="0.0.0", debug=True))

    await asyncio.wait_for(got.wait(), timeout=1.0)
    assert seen[0].profile == "default"
    assert container.settings.debug is True
    assert (tmp_path / "data").is_dir()
    assert (tmp_path / "logs").is_dir()
    assert (tmp_path / "data" / "assistant.db").exists()

    # Storage is wired: a session can be created and read back.
    session = await container.sessions.create(title="smoke")
    fetched = await container.sessions.get(session.id)
    assert fetched is not None and fetched.title == "smoke"

    # Builtin plugins are discovered and registered at startup, including
    # the high-risk automation tools gated by the confirmation flow.
    assert {"calculator", "timer", "notes"} <= set(container.plugins.names)
    assert {"file_ops", "processes", "power", "shell"} <= set(container.plugins.names)
    assert {"vision", "pdf"} <= set(container.plugins.names)
    # Web-facing plugins (register even without the 'web' extra; fail gracefully at call time).
    web_plugins = {
        "web_search", "wikipedia", "weather", "finance", "youtube", "download", "browser"
    }
    assert web_plugins <= set(container.plugins.names)
    productivity_plugins = {
        "calendar", "todo", "reminders", "alarms", "pomodoro", "clipboard_history",
        "translate", "writing_assistant", "summarize", "email_draft", "meeting_notes",
    }
    assert productivity_plugins <= set(container.plugins.names)
    # Integration packages discovered from plugins/<service>/, not plugins/builtin/.
    assert {"spotify", "google_calendar"} <= set(container.plugins.names)

    await container.aclose()
    assert container.bus.closed
