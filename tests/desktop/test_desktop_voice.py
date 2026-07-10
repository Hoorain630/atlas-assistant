"""Desktop voice runner: wiring, graceful degradation, amplitude tap (mocked)."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("PySide6")

import assistant.desktop.voice_runner as runner_mod  # noqa: E402
from assistant.core.bus import EventBus  # noqa: E402
from assistant.desktop.bridge import UiBridge  # noqa: E402
from assistant.desktop.voice_runner import (  # noqa: E402
    DesktopVoice,
    PipelineResponder,
    start_desktop_voice,
)
from assistant.voice.streaming_tts import block_level  # noqa: E402


@pytest.fixture
async def bus() -> Any:
    event_bus = EventBus()
    yield event_bus
    await event_bus.aclose()


class FakePipeline:
    def __init__(self, reply: str = "spoken reply") -> None:
        self.reply = reply
        self.calls: list[str] = []

    async def run(self, utterance: str) -> str:
        self.calls.append(utterance)
        return self.reply


def _container(bus: EventBus, **voice_overrides: Any) -> Any:
    voice = SimpleNamespace(
        in_desktop=True, mode="streaming", tts_api_key_env="CARTESIA_API_KEY",
        picovoice_key_env="PICOVOICE_ACCESS_KEY", barge_in=False,
        sample_rate=16000, aec_stream_delay_ms=60, barge_in_aggressiveness=2,
    )
    for key, value in voice_overrides.items():
        setattr(voice, key, value)
    return SimpleNamespace(settings=SimpleNamespace(voice=voice), bus=bus)


# -- amplitude tap -------------------------------------------------------------


def test_block_level_scales_and_clamps() -> None:
    import numpy as np

    assert block_level(None) == 0.0
    assert block_level(np.zeros(1024, dtype=np.float32)) == 0.0
    quiet = block_level(np.full(1024, 0.05, dtype=np.float32))
    loud = block_level(np.full(1024, 0.5, dtype=np.float32))
    assert 0.0 < quiet < loud <= 1.0
    assert block_level(np.full(1024, 5.0, dtype=np.float32)) == 1.0  # clamped


# -- responder adapter ---------------------------------------------------------


async def test_responder_mirrors_transcript_into_ui(bus: EventBus) -> None:
    pipeline = FakePipeline("It is 18C.")
    bridge = UiBridge(bus, pipeline)
    heard: list[str] = []
    replied: list[str] = []
    bridge.userMessage.connect(heard.append)
    bridge.responseReceived.connect(replied.append)

    reply = await PipelineResponder(pipeline, bridge).send("what's the weather?")

    assert reply == "It is 18C."
    assert pipeline.calls == ["what's the weather?"]  # routed through the agents
    assert heard == ["what's the weather?"]           # transcript reached the UI
    assert replied == ["It is 18C."]
    bridge.close()


# -- graceful degradation --------------------------------------------------------


async def test_disabled_by_config(bus: EventBus) -> None:
    pipeline = FakePipeline()
    bridge = UiBridge(bus, pipeline)
    assert await start_desktop_voice(_container(bus, in_desktop=False), pipeline, bridge) is None
    assert await start_desktop_voice(_container(bus, mode="simple"), pipeline, bridge) is None
    bridge.close()


async def test_missing_tts_key_degrades_with_notification(
    bus: EventBus, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(runner_mod, "resolve_api_key", lambda _name: None)
    pipeline = FakePipeline()
    bridge = UiBridge(bus, pipeline)
    notes: list[tuple[str, str]] = []
    bridge.notification.connect(lambda title, body: notes.append((title, body)))

    voice = await start_desktop_voice(_container(bus), pipeline, bridge)

    assert voice is None  # text-only, no crash
    assert notes and notes[0][0] == "Voice unavailable"
    assert "CARTESIA_API_KEY" in notes[0][1]
    bridge.close()


# -- the background task ---------------------------------------------------------


class FakeLoop:
    def __init__(self) -> None:
        self.turns = 0

    async def process_once(self) -> None:
        self.turns += 1
        await asyncio.sleep(0.01)


class FakeListener:
    def __init__(self) -> None:
        self.shutdowns = 0

    def shutdown(self) -> None:
        self.shutdowns += 1


async def test_desktop_voice_runs_turns_and_closes() -> None:
    loop = FakeLoop()
    listener = FakeListener()
    voice = DesktopVoice(loop, listener, ("jarvis",))
    voice.start()
    await asyncio.sleep(0.08)  # let a few turns run
    await voice.aclose()

    assert loop.turns >= 2          # the loop actually cycled
    assert listener.shutdowns == 1  # listener released on close
    turns_after = loop.turns
    await asyncio.sleep(0.03)
    assert loop.turns == turns_after  # fully stopped


async def test_aclose_before_start_is_safe() -> None:
    voice = DesktopVoice(FakeLoop(), FakeListener(), ("jarvis",))
    await voice.aclose()  # no task yet - must not raise


class FlakyLoop:
    """Fails some turns - the runner must survive and keep listening."""

    def __init__(self, fail_first: int) -> None:
        self.turns = 0
        self._fail_first = fail_first

    async def process_once(self) -> None:
        self.turns += 1
        await asyncio.sleep(0.005)
        if self.turns <= self._fail_first:
            raise RuntimeError("TTS hiccup")


async def test_one_failed_turn_does_not_kill_voice() -> None:
    loop = FlakyLoop(fail_first=1)
    voice = DesktopVoice(loop, FakeListener(), ("jarvis",))
    voice.start()
    await asyncio.sleep(0.08)
    await voice.aclose()
    assert loop.turns >= 3  # kept looping after the failure


async def test_repeated_failures_notify_once_and_back_off(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(DesktopVoice, "_FAILURE_BACKOFF_SECONDS", 0.02)
    troubles: list[str] = []
    loop = FlakyLoop(fail_first=10_000)  # never recovers
    voice = DesktopVoice(loop, FakeListener(), ("jarvis",), on_trouble=troubles.append)
    voice.start()
    await asyncio.sleep(0.25)
    await voice.aclose()
    assert len(troubles) == 1               # notified exactly once
    assert "voice turns failed" in troubles[0].lower()
    assert loop.turns >= 4                  # still trying (backed off, not dead)