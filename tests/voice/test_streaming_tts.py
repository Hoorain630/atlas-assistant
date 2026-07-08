"""Streaming Cartesia TTS: prosody mapping, chunk decode, interruption."""

from __future__ import annotations

import base64
import threading
from typing import Any

import numpy as np

from assistant.core.config import VoiceSettings
from assistant.voice import streaming_tts
from assistant.voice.streaming_tts import (
    CartesiaStreamingSpeaker,
    build_prosody,
    decode_chunk,
)


def test_build_prosody_speed_only() -> None:
    assert build_prosody(VoiceSettings(tts_speed="fast")) == {"speed": "fast"}


def test_build_prosody_with_emotion_and_volume() -> None:
    prosody = build_prosody(VoiceSettings(tts_speed="slow", tts_emotion="excited", tts_volume=0.8))
    assert prosody["speed"] == "slow"
    assert prosody["generation_config"] == {"emotion": "excited", "volume": 0.8}


def test_decode_chunk_roundtrip() -> None:
    samples = np.array([0.1, -0.2, 0.3], dtype=np.float32)
    encoded = base64.b64encode(samples.tobytes()).decode()
    assert np.allclose(decode_chunk(encoded), samples)


# -- fakes for the streaming speaker -----------------------------------------


class _Chunk:
    type = "chunk"

    def __init__(self, data: str) -> None:
        self.data = data


class _Done:
    type = "done"


class _FakeTts:
    def __init__(self, events: list[Any]) -> None:
        self._events = events
        self.kwargs: dict[str, Any] = {}

    def sse(self, **kwargs: Any) -> Any:
        self.kwargs = kwargs
        return iter(self._events)


class _FakeCartesia:
    def __init__(self, events: list[Any]) -> None:
        self.tts = _FakeTts(events)


class _FakeOut:
    def __init__(self, on_write: Any) -> None:
        self._on_write = on_write

    def __enter__(self) -> _FakeOut:
        return self

    def __exit__(self, *exc: object) -> bool:
        return False

    def write(self, data: Any) -> None:
        self._on_write(data)

    def abort(self) -> None:
        self.aborted = True


class _FakeSd:
    def __init__(self, on_write: Any) -> None:
        self._on_write = on_write

    def OutputStream(self, **_kwargs: Any) -> _FakeOut:  # noqa: N802 - mimics sounddevice
        return _FakeOut(self._on_write)


def _chunk(data: np.ndarray) -> _Chunk:
    return _Chunk(base64.b64encode(data.tobytes()).decode())


async def test_streams_all_chunks(monkeypatch) -> None:
    samples = np.array([0.1, 0.2], dtype=np.float32)
    events = [_chunk(samples), _chunk(samples), _Done()]
    writes: list[Any] = []
    monkeypatch.setattr(streaming_tts, "_sounddevice", lambda: _FakeSd(writes.append))

    speaker = CartesiaStreamingSpeaker(api_key="k", voice=VoiceSettings(tts_speed="fast"))
    speaker._client = _FakeCartesia(events)

    completed = await speaker.speak("hello")

    assert completed is True
    assert len(writes) == 2  # two chunk events played; 'done' skipped
    assert speaker._client.tts.kwargs["speed"] == "fast"  # prosody forwarded
    assert speaker._client.tts.kwargs["voice"] == {"mode": "id", "id": VoiceSettings().tts_voice_id}


async def test_interrupt_stops_playback(monkeypatch) -> None:
    samples = np.array([0.1], dtype=np.float32)
    events = [_chunk(samples) for _ in range(10)] + [_Done()]
    stop = threading.Event()
    writes: list[Any] = []

    def on_write(data: Any) -> None:
        writes.append(data)
        if len(writes) >= 2:
            stop.set()  # simulate barge-in after 2 chunks

    monkeypatch.setattr(streaming_tts, "_sounddevice", lambda: _FakeSd(on_write))
    speaker = CartesiaStreamingSpeaker(api_key="k", voice=VoiceSettings())
    speaker._client = _FakeCartesia(events)

    completed = await speaker.speak("a long reply", stop=stop)

    assert completed is False  # interrupted, not finished
    assert len(writes) == 2  # stopped immediately, did not play all 10


async def test_empty_text_is_noop() -> None:
    speaker = CartesiaStreamingSpeaker(api_key="k", voice=VoiceSettings())
    # No client set: touching the backend would raise.
    assert await speaker.speak("   ") is True
