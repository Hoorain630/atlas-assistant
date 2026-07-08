"""STT segment-joining and TTS byte-decoding, with backends injected."""

from __future__ import annotations

from typing import Any

import numpy as np

from assistant.voice.stt import WhisperTranscriber
from assistant.voice.tts import CartesiaSpeaker


class _Segment:
    def __init__(self, text: str) -> None:
        self.text = text


class _FakeWhisper:
    def __init__(self, segments: list[_Segment]) -> None:
        self._segments = segments
        self.seen: list[Any] = []

    def transcribe(self, audio: Any, language: str | None = None) -> tuple[list[_Segment], dict]:
        self.seen.append(audio)
        return self._segments, {"language": "en"}


async def test_transcriber_joins_and_strips_segments() -> None:
    transcriber = WhisperTranscriber()
    transcriber._model = _FakeWhisper([_Segment(" Hello "), _Segment(" world ")])

    text = await transcriber.transcribe(np.zeros(16000, dtype=np.float32))

    assert text == "Hello world"


async def test_transcriber_empty_audio_short_circuits() -> None:
    transcriber = WhisperTranscriber()
    transcriber._model = _FakeWhisper([_Segment("should not be used")])

    assert await transcriber.transcribe(np.zeros(0, dtype=np.float32)) == ""
    assert transcriber._model.seen == []  # model never invoked


class _FakeTts:
    def __init__(self, payload: Any) -> None:
        self.payload = payload
        self.kwargs: dict[str, Any] = {}

    def bytes(self, **kwargs: Any) -> Any:
        self.kwargs = kwargs
        return self.payload


class _FakeCartesia:
    def __init__(self, payload: Any) -> None:
        self.tts = _FakeTts(payload)


def _speaker(payload: Any) -> CartesiaSpeaker:
    speaker = CartesiaSpeaker(api_key="k", voice_id="v", sample_rate=44100)
    speaker._client = _FakeCartesia(payload)
    return speaker


def test_synthesize_decodes_raw_pcm_bytes() -> None:
    samples = np.array([0.0, 0.25, -0.5, 1.0], dtype=np.float32)
    speaker = _speaker(samples.tobytes())

    audio = speaker._synthesize("hello")

    assert np.array_equal(audio, samples)
    # Requested raw float32 PCM at the configured rate.
    fmt = speaker._client.tts.kwargs["output_format"]  # type: ignore[attr-defined]
    assert fmt == {"container": "raw", "encoding": "pcm_f32le", "sample_rate": 44100}
    assert speaker._client.tts.kwargs["voice"] == {"mode": "id", "id": "v"}  # type: ignore[attr-defined]


def test_synthesize_joins_chunked_iterator() -> None:
    samples = np.array([0.1, 0.2, 0.3], dtype=np.float32)
    raw = samples.tobytes()
    speaker = _speaker([raw[:4], raw[4:]])  # streamed in two byte chunks

    audio = speaker._synthesize("hi")

    assert np.allclose(audio, samples)


async def test_speak_empty_text_is_a_noop() -> None:
    speaker = CartesiaSpeaker(api_key="k", voice_id="v")
    # No client set: if speak() touched the backend this would raise.
    await speaker.speak("   ")
