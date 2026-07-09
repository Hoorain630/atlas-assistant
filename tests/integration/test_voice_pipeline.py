"""End-to-end: voice -> transcription -> response -> TTS (all I/O mocked).

The push-to-talk loop is driven with fake audio backends; one test wires the
responder to the real agent pipeline so a spoken utterance flows all the way
through agent routing + a plugin and back out to (fake) TTS.
"""

from __future__ import annotations

from typing import Any

from pipeline_fakes import ScriptedToolRouter, StubEchoPlugin, build_text_pipeline

from assistant.core.bus import EventBus
from assistant.voice.pipeline import VoiceLoop


class FakeRecorder:
    sample_rate = 16000

    def __init__(self, *, duration: float = 1.0) -> None:
        self.duration = duration
        self.started = False

    def start(self) -> None:
        self.started = True

    def stop(self) -> bytes:
        return b"pcm-audio"

    def duration_seconds(self, audio: Any) -> float:
        return self.duration


class FakeTranscriber:
    def __init__(self, text: str) -> None:
        self.text = text

    async def transcribe(self, audio: Any) -> str:
        return self.text


class EchoResponder:
    async def send(self, text: str) -> str:
        return f"reply to: {text}"


class RecordingSpeaker:
    def __init__(self) -> None:
        self.spoken: list[str] = []

    async def speak(self, text: str) -> None:
        self.spoken.append(text)


class PipelineResponder:
    def __init__(self, pipeline: Any) -> None:
        self._pipeline = pipeline

    async def send(self, text: str) -> str:
        return await self._pipeline.run(text)


def _loop(recorder: Any, transcriber: Any, responder: Any, speaker: Any) -> tuple[VoiceLoop, list]:
    log: list[str] = []
    loop = VoiceLoop(
        recorder=recorder, transcriber=transcriber, responder=responder,
        speaker=speaker, emit=log.append,
    )
    return loop, log


async def test_full_voice_turn_reaches_tts() -> None:
    speaker = RecordingSpeaker()
    loop, log = _loop(FakeRecorder(), FakeTranscriber("what time is it"), EchoResponder(), speaker)

    await loop.on_ptt_down()
    assert loop.state == "recording"
    await loop.on_ptt_up()

    assert loop.state == "idle"
    assert speaker.spoken == ["reply to: what time is it"]  # response reached TTS
    assert "you: what time is it" in log


async def test_too_short_audio_is_skipped() -> None:
    speaker = RecordingSpeaker()
    loop, log = _loop(FakeRecorder(duration=0.05), FakeTranscriber("hi"), EchoResponder(), speaker)
    await loop.on_ptt_down()
    await loop.on_ptt_up()
    assert speaker.spoken == []  # never spoke
    assert any("too short" in line for line in log)


async def test_empty_transcript_is_skipped() -> None:
    speaker = RecordingSpeaker()
    loop, log = _loop(FakeRecorder(), FakeTranscriber("   "), EchoResponder(), speaker)
    await loop.on_ptt_down()
    await loop.on_ptt_up()
    assert speaker.spoken == []
    assert any("didn't catch" in line for line in log)


async def test_voice_through_real_agent_pipeline(bus: EventBus) -> None:
    router = ScriptedToolRouter(
        tool_name="echo", tool_args={"text": "the news"}, final_text="Here's your update.",
    )
    pipeline, _registry = build_text_pipeline(bus, router, plugin=StubEchoPlugin())
    pipeline.start()
    speaker = RecordingSpeaker()
    loop, _log = _loop(
        FakeRecorder(), FakeTranscriber("read the news"), PipelineResponder(pipeline), speaker
    )
    try:
        await loop.on_ptt_down()
        await loop.on_ptt_up()
    finally:
        pipeline.stop()

    # Spoken audio -> transcript -> agent routing -> plugin -> reply -> TTS.
    assert speaker.spoken == ["Here's your update."]
