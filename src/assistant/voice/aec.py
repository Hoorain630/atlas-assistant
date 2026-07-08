"""Acoustic echo cancellation for full-duplex barge-in.

Without AEC, the barge-in monitor hears the assistant's own TTS coming back
through the speakers and interrupts itself. This wraps WebRTC's Audio
Processing Module (AEC3) via ``aec-audio-processing`` - chosen over
``webrtc-audio-processing`` and ``speexdsp`` because it's the only one with
a current Windows / Python 3.13 wheel (the others are source-only and don't
build cleanly on Windows).

Usage per 10 ms frame: feed the reference (exactly what was sent to the
output device) with :meth:`process_reference`, then the raw mic frame with
:meth:`process_capture`, which returns the echo-cancelled signal. Run VAD /
wake-word / interrupt detection on that cleaned output, never on raw mic.
"""

from __future__ import annotations

import threading
from typing import Any

import numpy as np

from assistant.voice.errors import VoiceError

_INT16_MAX = 32767


class EchoCanceller:
    """WebRTC APM echo canceller operating on int16 10 ms mono frames."""

    def __init__(
        self,
        *,
        sample_rate: int = 16000,
        stream_delay_ms: int = 60,
        noise_suppression: bool = True,
    ) -> None:
        processor_cls = _audio_processor()
        try:
            apm = processor_cls(
                enable_aec=True,
                enable_ns=noise_suppression,
                enable_agc=False,  # AGC can amplify residual echo into false VAD trips
                enable_vad=False,  # VAD runs separately on the cleaned output
            )
            apm.set_stream_format(sample_rate, 1)
            apm.set_reverse_stream_format(sample_rate, 1)
            apm.set_stream_delay(stream_delay_ms)
            self.frame_size: int = int(apm.get_frame_size())
        except Exception as exc:
            raise VoiceError(f"could not initialize the echo canceller: {exc}") from exc
        self._apm = apm
        self.sample_rate = sample_rate

    def process_reference(self, far: np.ndarray) -> None:
        """Feed one far-end (played) frame so the AEC can model the echo."""
        self._apm.process_reverse_stream(self._as_bytes(far))

    def process_capture(self, near: np.ndarray) -> np.ndarray:
        """Return the echo-cancelled version of one near-end (mic) frame."""
        cleaned = self._apm.process_stream(self._as_bytes(near))
        return np.frombuffer(cleaned, dtype=np.int16)

    def _as_bytes(self, frame: np.ndarray) -> bytes:
        if frame.dtype != np.int16:
            frame = frame.astype(np.int16)
        if frame.shape[0] != self.frame_size:
            raise VoiceError(
                f"AEC expects {self.frame_size}-sample frames, got {frame.shape[0]}",
                kind="backend_error",
            )
        return frame.tobytes()


class ReferenceTap:
    """Thread-safe FIFO of played audio, feeding the AEC's far-end.

    The speaker pushes float32 output frames as it plays them; the barge-in
    monitor pulls int16 frames aligned to its mic callback. Bounded so a
    speaker that races ahead drops the oldest audio and re-aligns.
    """

    def __init__(self, *, sample_rate: int = 16000, max_seconds: float = 2.0) -> None:
        self.sample_rate = sample_rate
        self._max = int(sample_rate * max_seconds)
        self._buffer = np.zeros(0, dtype=np.int16)
        self._lock = threading.Lock()

    def push(self, samples: np.ndarray) -> None:
        clipped = np.clip(samples, -1.0, 1.0)
        as_int16 = (clipped * _INT16_MAX).astype(np.int16)
        with self._lock:
            self._buffer = np.concatenate([self._buffer, as_int16])
            if self._buffer.shape[0] > self._max:
                self._buffer = self._buffer[-self._max :]  # keep most recent

    def pull(self, count: int) -> np.ndarray:
        with self._lock:
            available = self._buffer.shape[0]
            if available >= count:
                out = self._buffer[:count]
                self._buffer = self._buffer[count:]
                return out.copy()
            out = np.zeros(count, dtype=np.int16)
            out[:available] = self._buffer
            self._buffer = np.zeros(0, dtype=np.int16)
            return out


def _audio_processor() -> Any:
    try:
        from aec_audio_processing import AudioProcessor
    except ImportError as exc:
        raise VoiceError(
            "echo cancellation needs aec-audio-processing (the 'voice-streaming' extra)",
            kind="backend_missing",
        ) from exc
    return AudioProcessor
