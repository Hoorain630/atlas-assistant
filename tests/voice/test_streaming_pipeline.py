"""StreamingVoiceLoop orchestration and the mode-selecting dispatcher."""

from __future__ import annotations

import threading
from collections.abc import Callable
from types import SimpleNamespace
from typing import Any

import assistant.voice.pipeline as pipeline_mod
import assistant.voice.streaming_pipeline as streaming_mod
from assistant.llm.errors import ProviderError
from assistant.voice.errors import VoiceError
from assistant.voice.streaming_pipeline import StreamingVoiceLoop


class FakeListener:
    def __init__(self, transcripts: list[str]) -> None:
        self._transcripts = list(transcripts)
        self.shutdown_called = False
        self.wakeups = 0

    async def listen(self, on_partial: Callable[[str], None]) -> str:
        on_partial("partial guess...")
        return self._transcripts.pop(0) if self._transcripts else ""

    def wakeup(self) -> None:
        self.wakeups += 1

    def shutdown(self) -> None:
        self.shutdown_called = True


class FakeResponder:
    def __init__(self, reply: str = "sure thing", error: Exception | None = None) -> None:
        self.reply = reply
        self.error = error
        self.sent: list[str] = []

    async def send(self, text: str) -> str:
        self.sent.append(text)
        if self.error is not None:
            raise self.error
        return self.reply


class FakeSpeaker:
    def __init__(self, *, completed: bool = True) -> None:
        self._completed = completed
        self.spoken: list[str] = []
        self.got_reference = False

    async def speak(
        self, text: str, *, stop: threading.Event | None = None, reference: Any = None
    ) -> bool:
        self.spoken.append(text)
        self.got_reference = reference is not None
        return self._completed


class FakeMonitor:
    def __init__(self, *, start_error: VoiceError | None = None) -> None:
        self.start_error = start_error
        self.sample_rate = 16000
        self.started = False
        self.stopped = False
        self.reference: Any = None

    def start(self, trigger: threading.Event, reference: Any) -> None:
        if self.start_error is not None:
            raise self.start_error
        self.started = True
        self.reference = reference

    def stop(self) -> None:
        self.stopped = True


def _loop(**overrides: Any) -> tuple[StreamingVoiceLoop, dict[str, Any], list[str]]:
    parts: dict[str, Any] = {
        "listener": FakeListener(["what's the weather"]),
        "responder": FakeResponder(),
        "speaker": FakeSpeaker(),
        "monitor": FakeMonitor(),
    }
    parts.update(overrides)
    events: list[str] = []
    loop = StreamingVoiceLoop(
        listener=parts["listener"],
        responder=parts["responder"],
        speaker=parts["speaker"],
        barge_in_monitor=parts["monitor"],
        emit=events.append,
        partial_sink=lambda _t: None,
    )
    return loop, parts, events


async def test_full_turn_listens_answers_and_speaks() -> None:
    loop, parts, events = _loop()

    await loop.process_once()

    assert parts["responder"].sent == ["what's the weather"]
    assert parts["speaker"].spoken == ["sure thing"]
    assert parts["monitor"].started and parts["monitor"].stopped  # barge-in armed then released
    assert parts["monitor"].reference is not None  # AEC reference tap wired in
    assert parts["speaker"].got_reference is True  # ...and handed to the speaker
    assert any("you: what's the weather" in e for e in events)
    assert any("assistant: sure thing" in e for e in events)


async def test_interruption_is_reported() -> None:
    loop, _parts, events = _loop(speaker=FakeSpeaker(completed=False))

    await loop.process_once()

    assert any("interrupted" in e for e in events)


async def test_follow_up_window_opens_after_reply() -> None:
    loop, parts, _events = _loop()
    await loop.process_once()
    assert parts["listener"].wakeups == 1  # no wake word needed for a follow-up


async def test_follow_up_window_opens_after_barge_in() -> None:
    # An interruption means the user is already talking - keep listening.
    loop, parts, _events = _loop(speaker=FakeSpeaker(completed=False))
    await loop.process_once()
    assert parts["listener"].wakeups == 1


async def test_no_follow_up_window_when_nothing_was_said() -> None:
    loop, parts, _events = _loop(listener=FakeListener([""]))
    await loop.process_once()
    assert parts["listener"].wakeups == 0  # empty catch -> back to wake-gated

    loop2, parts2, _e = _loop(
        responder=FakeResponder(error=ProviderError("no credits", provider="x"))
    )
    await loop2.process_once()
    assert parts2["listener"].wakeups == 0  # failed turn -> no window


async def test_empty_transcript_skips_turn() -> None:
    loop, parts, _events = _loop(listener=FakeListener([""]))

    await loop.process_once()

    assert parts["responder"].sent == []
    assert parts["speaker"].spoken == []


async def test_provider_error_reported_without_speaking() -> None:
    loop, parts, events = _loop(
        responder=FakeResponder(error=ProviderError("no credits", provider="x"))
    )

    await loop.process_once()

    assert parts["speaker"].spoken == []
    assert any("model call failed" in e for e in events)


async def test_barge_in_monitor_failure_still_speaks() -> None:
    monitor = FakeMonitor(start_error=VoiceError("no second mic", kind="device_error"))
    loop, parts, _events = _loop(monitor=monitor)

    await loop.process_once()

    # Monitor couldn't arm, but the reply is still spoken (barge-in just off).
    assert parts["speaker"].spoken == ["sure thing"]
    assert monitor.stopped is False  # never started, so never stopped


# -- dispatcher: streaming with simple-mode fallback --------------------------


def _fake_container(mode: str) -> Any:
    return SimpleNamespace(settings=SimpleNamespace(voice=SimpleNamespace(mode=mode)))


def _recorder(name: str, calls: list[str], *, raise_exc: Exception | None = None) -> Any:
    async def _run(
        container: Any, *, provider: str | None = None, new_session: bool = False
    ) -> None:
        calls.append(name)
        if raise_exc is not None:
            raise raise_exc

    return _run


async def test_simple_mode_runs_simple_only(monkeypatch) -> None:
    calls: list[str] = []
    monkeypatch.setattr(pipeline_mod, "run_simple_session", _recorder("simple", calls))
    monkeypatch.setattr(streaming_mod, "run_streaming_session", _recorder("streaming", calls))

    await pipeline_mod.run_voice_session(_fake_container("simple"))

    assert calls == ["simple"]


async def test_streaming_mode_runs_streaming_only(monkeypatch) -> None:
    calls: list[str] = []
    monkeypatch.setattr(pipeline_mod, "run_simple_session", _recorder("simple", calls))
    monkeypatch.setattr(streaming_mod, "run_streaming_session", _recorder("streaming", calls))

    await pipeline_mod.run_voice_session(_fake_container("streaming"))

    assert calls == ["streaming"]


async def test_streaming_failure_falls_back_to_simple(monkeypatch) -> None:
    calls: list[str] = []
    monkeypatch.setattr(pipeline_mod, "run_simple_session", _recorder("simple", calls))
    monkeypatch.setattr(
        streaming_mod,
        "run_streaming_session",
        _recorder("streaming", calls, raise_exc=VoiceError("no wake key", kind="auth")),
    )

    await pipeline_mod.run_voice_session(_fake_container("streaming"))

    assert calls == ["streaming", "simple"]  # tried streaming, fell back
