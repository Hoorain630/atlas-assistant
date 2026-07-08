"""VoiceLoop state machine: PTT flow, guards, and error handling (no hardware)."""

from __future__ import annotations

from typing import Any

from assistant.llm.errors import ProviderError
from assistant.voice.errors import VoiceError
from assistant.voice.pipeline import VoiceLoop


class FakeRecorder:
    def __init__(self, samples: int = 32000, *, start_error: bool = False) -> None:
        self.sample_rate = 16000
        self._samples = samples
        self._start_error = start_error
        self.started = 0
        self.stopped = 0

    def start(self) -> None:
        self.started += 1
        if self._start_error:
            raise VoiceError("mic busy", kind="device_error")

    def stop(self) -> Any:
        self.stopped += 1
        return [0.0] * self._samples  # len() is all the loop needs

    def duration_seconds(self, audio: Any) -> float:
        return len(audio) / self.sample_rate


class FakeTranscriber:
    def __init__(self, text: str = "hello atlas") -> None:
        self.text = text
        self.calls: list[Any] = []

    async def transcribe(self, audio: Any) -> str:
        self.calls.append(audio)
        return self.text


class FakeResponder:
    def __init__(self, reply: str = "hi, how can I help?") -> None:
        self.reply = reply
        self.sent: list[str] = []

    async def send(self, text: str) -> str:
        self.sent.append(text)
        return self.reply


class FakeSpeaker:
    def __init__(self) -> None:
        self.spoken: list[str] = []

    async def speak(self, text: str) -> None:
        self.spoken.append(text)


def _loop(**overrides: Any) -> tuple[VoiceLoop, dict[str, Any], list[str]]:
    parts = {
        "recorder": FakeRecorder(),
        "transcriber": FakeTranscriber(),
        "responder": FakeResponder(),
        "speaker": FakeSpeaker(),
    }
    parts.update(overrides)
    events: list[str] = []
    loop = VoiceLoop(
        recorder=parts["recorder"],
        transcriber=parts["transcriber"],
        responder=parts["responder"],
        speaker=parts["speaker"],
        min_audio_seconds=0.3,
        emit=events.append,
    )
    return loop, parts, events


async def test_full_turn_records_transcribes_answers_speaks() -> None:
    loop, parts, events = _loop()

    await loop.on_ptt_down()
    assert loop.state == "recording"
    assert parts["recorder"].started == 1

    await loop.on_ptt_up()
    assert loop.state == "idle"
    assert parts["transcriber"].calls  # transcribed the audio
    assert parts["responder"].sent == ["hello atlas"]  # transcript went to chat
    assert parts["speaker"].spoken == ["hi, how can I help?"]  # reply was spoken
    assert any("you: hello atlas" in e for e in events)
    assert any("assistant: hi, how can I help?" in e for e in events)


async def test_press_while_processing_is_ignored() -> None:
    loop, parts, _events = _loop()
    loop._state = "processing"  # simulate mid-turn

    await loop.on_ptt_down()

    assert parts["recorder"].started == 0  # no new recording started


async def test_release_without_recording_does_nothing() -> None:
    loop, parts, _events = _loop()
    await loop.on_ptt_up()  # never pressed
    assert parts["recorder"].stopped == 0
    assert parts["responder"].sent == []


async def test_too_short_audio_is_discarded() -> None:
    loop, parts, events = _loop(recorder=FakeRecorder(samples=1000))  # ~0.06s < 0.3s

    await loop.on_ptt_down()
    await loop.on_ptt_up()

    assert parts["responder"].sent == []  # never sent to the model
    assert parts["speaker"].spoken == []
    assert any("too short" in e for e in events)
    assert loop.state == "idle"


async def test_empty_transcript_is_skipped() -> None:
    loop, parts, events = _loop(transcriber=FakeTranscriber(text="   "))

    await loop.on_ptt_down()
    await loop.on_ptt_up()

    assert parts["responder"].sent == []
    assert any("didn't catch that" in e for e in events)


async def test_mic_open_failure_returns_to_idle() -> None:
    loop, _parts, events = _loop(recorder=FakeRecorder(start_error=True))

    await loop.on_ptt_down()

    assert loop.state == "idle"  # did not get stuck in 'recording'
    assert any("[error]" in e for e in events)


async def test_model_error_is_reported_and_recovers() -> None:
    class BoomResponder:
        async def send(self, text: str) -> str:
            raise ProviderError("no credits", provider="fake")

    loop, parts, events = _loop(responder=BoomResponder())

    await loop.on_ptt_down()
    await loop.on_ptt_up()

    assert loop.state == "idle"  # recovered, ready for the next turn
    assert parts["speaker"].spoken == []
    assert any("model call failed" in e for e in events)


async def test_tts_error_is_reported() -> None:
    class BoomSpeaker:
        async def speak(self, text: str) -> None:
            raise VoiceError("cartesia 401", kind="auth")

    loop, _parts, events = _loop(speaker=BoomSpeaker())

    await loop.on_ptt_down()
    await loop.on_ptt_up()

    assert loop.state == "idle"
    assert any("[error]" in e for e in events)
