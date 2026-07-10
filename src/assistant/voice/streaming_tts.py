"""Streaming Cartesia TTS with immediate interruption (barge-in).

Uses Cartesia's SSE endpoint (``tts.sse``) to receive audio chunks as they
are generated and plays them through a sounddevice output stream as they
arrive - low first-audio latency. A ``threading.Event`` stops playback
between chunks (tens of ms), so the barge-in monitor can cut the assistant
off the moment the user speaks. Prosody (speed / emotion / volume) comes
from config.
"""

from __future__ import annotations

import asyncio
import base64
import threading
from collections.abc import Callable, Iterable
from typing import Any, Protocol

from loguru import logger

from assistant.core.config import VoiceSettings
from assistant.voice.errors import VoiceError

# Play audio in small sub-blocks so barge-in is noticed within ~one block
# (~23 ms at 44.1 kHz) rather than only at chunk boundaries.
_WRITE_BLOCK = 1024


class ReferenceSink(Protocol):
    """Receives the exact audio being sent to the output device (for AEC)."""

    sample_rate: int

    def push(self, samples: Any) -> None: ...


class StreamingSpeaker(Protocol):
    """Speaks text, interruptible via a stop event; True if it finished."""

    async def speak(
        self,
        text: str,
        *,
        stop: threading.Event | None = None,
        reference: ReferenceSink | None = None,
    ) -> bool: ...


def build_prosody(voice: VoiceSettings) -> dict[str, Any]:
    """Map config prosody to Cartesia tts.sse kwargs. Pure/testable.

    ``speed`` (slow/normal/fast) works on sonic-2; ``emotion``/``volume`` go
    in ``generation_config`` and only take effect on sonic-3 / sonic-3.5.
    """
    kwargs: dict[str, Any] = {"speed": voice.tts_speed}
    generation_config: dict[str, Any] = {}
    if voice.tts_emotion:
        generation_config["emotion"] = voice.tts_emotion
    if voice.tts_volume is not None:
        generation_config["volume"] = voice.tts_volume
    if generation_config:
        kwargs["generation_config"] = generation_config
    return kwargs


def decode_chunk(data_b64: str) -> Any:
    """Decode one base64 pcm_f32le SSE chunk to a float32 ndarray. Pure."""
    import numpy as np

    raw = base64.b64decode(data_b64)
    return np.frombuffer(raw, dtype=np.float32)


def block_level(block: Any, *, gain: float = 3.0) -> float:
    """RMS level of one playback block, scaled to 0..1. Pure/testable.

    Feeds the orb's audio-reactive speaking ring with what is actually
    coming out of the speaker.
    """
    import numpy as np

    if block is None or getattr(block, "size", 0) == 0:
        return 0.0
    level = float(np.sqrt(np.mean(np.square(block, dtype=np.float64)))) * gain
    return 0.0 if level < 0.0 else 1.0 if level > 1.0 else level


class CartesiaStreamingSpeaker:
    """Streaming TTS: SSE audio chunks played as they arrive, interruptible.

    ``level_callback`` (optional) receives a 0..1 RMS level per playback block
    for live visualizers (the orb's speaking ring). It is called from the
    playback worker thread - keep it cheap and thread-safe (emitting a Qt
    signal is fine; Qt queues it to the GUI thread).
    """

    def __init__(
        self,
        *,
        api_key: str,
        voice: VoiceSettings,
        level_callback: Callable[[float], None] | None = None,
    ) -> None:
        self._api_key = api_key
        self._voice = voice
        self._level_callback = level_callback
        self._client: Any = None

    async def speak(
        self,
        text: str,
        *,
        stop: threading.Event | None = None,
        reference: ReferenceSink | None = None,
    ) -> bool:
        if not text.strip():
            return True
        # When AEC barge-in is active, play at the reference (mic) rate so the
        # far-end reference lines up with the mic frames without resampling.
        rate = reference.sample_rate if reference is not None else self._voice.tts_sample_rate
        return await asyncio.to_thread(
            self._stream_and_play, text, stop or threading.Event(), rate, reference
        )

    def _stream_and_play(
        self, text: str, stop: threading.Event, output_rate: int, reference: ReferenceSink | None
    ) -> bool:
        import numpy as np

        client = self._get_client()
        sd = _sounddevice()
        prosody = build_prosody(self._voice)
        try:
            events: Iterable[Any] = client.tts.sse(
                model_id=self._voice.tts_model,
                transcript=text,
                voice={"mode": "id", "id": self._voice.tts_voice_id},
                output_format={
                    "container": "raw",
                    "encoding": "pcm_f32le",
                    "sample_rate": output_rate,
                },
                **prosody,
            )
        except Exception as exc:
            raise VoiceError(f"Cartesia streaming request failed: {exc}") from exc

        completed = True
        try:
            # latency='low' keeps little audio buffered, so aborting on
            # barge-in stops sound within tens of ms rather than draining a
            # large queue.
            with sd.OutputStream(
                samplerate=output_rate,
                channels=1,
                dtype="float32",
                latency="low",
            ) as out:
                for event in events:
                    if getattr(event, "type", None) != "chunk":
                        if getattr(event, "type", None) == "error":
                            raise VoiceError(f"Cartesia stream error: {event}")
                        continue
                    samples = decode_chunk(event.data).astype(np.float32)
                    for start in range(0, samples.size, _WRITE_BLOCK):
                        if stop.is_set():
                            out.abort()  # discard buffered audio -> immediate stop
                            completed = False
                            break
                        block = samples[start : start + _WRITE_BLOCK]
                        if reference is not None:
                            # Feed the AEC exactly what goes to the speaker.
                            reference.push(block)
                        if self._level_callback is not None:
                            with _suppress():  # a visualizer bug must not kill TTS
                                self._level_callback(block_level(block))
                        out.write(block.reshape(-1, 1))
                    if not completed:
                        break
        except VoiceError:
            raise
        except Exception as exc:
            raise VoiceError(f"streaming playback failed: {exc}", kind="device_error") from exc
        finally:
            with _suppress():
                events_close = getattr(events, "close", None)
                if callable(events_close):
                    events_close()
        if not completed:
            logger.debug("TTS playback interrupted by barge-in")
        return completed

    def _get_client(self) -> Any:
        if self._client is None:
            try:
                from cartesia import Cartesia
            except ImportError as exc:
                raise VoiceError(
                    "streaming TTS needs the cartesia SDK (part of the 'voice' extra)",
                    kind="backend_missing",
                ) from exc
            self._client = Cartesia(api_key=self._api_key)
        return self._client


class _suppress:
    def __enter__(self) -> None:
        return None

    def __exit__(self, *exc: object) -> bool:
        return True  # swallow errors from best-effort stream close


def _sounddevice() -> Any:
    try:
        import sounddevice as sd
    except (ImportError, OSError) as exc:
        raise VoiceError(
            "audio playback needs sounddevice (part of the 'voice' extra)",
            kind="backend_missing",
        ) from exc
    return sd
