"""Microphone capture for push-to-talk (sounddevice).

Records mono float32 at the STT sample rate (16 kHz for Whisper) into an
in-memory buffer between ``start()`` and ``stop()``. The audio backend is
lazy-imported so the package loads without it.
"""

from __future__ import annotations

from typing import Any

from assistant.voice.errors import VoiceError


class AudioRecorder:
    """Buffered microphone recorder; start on key-down, stop on key-up."""

    def __init__(self, sample_rate: int = 16000) -> None:
        self.sample_rate = sample_rate
        self._frames: list[Any] = []
        self._stream: Any = None

    def start(self) -> None:
        """Open the mic stream and begin buffering frames."""
        sd = _sounddevice()
        self._frames = []
        try:
            self._stream = sd.InputStream(
                samplerate=self.sample_rate,
                channels=1,
                dtype="float32",
                callback=self._on_frames,
            )
            self._stream.start()
        except Exception as exc:
            self._stream = None
            raise VoiceError(f"could not open the microphone: {exc}", kind="device_error") from exc

    def _on_frames(self, indata: Any, _frames: int, _time: Any, _status: Any) -> None:
        # Runs on the sounddevice callback thread - just copy and stash.
        self._frames.append(indata.copy())

    def stop(self) -> Any:
        """Close the stream and return the captured mono float32 audio."""
        import numpy as np

        if self._stream is not None:
            try:
                self._stream.stop()
                self._stream.close()
            finally:
                self._stream = None
        if not self._frames:
            return np.zeros(0, dtype=np.float32)
        audio = np.concatenate(self._frames, axis=0)
        self._frames = []
        return audio.reshape(-1)  # flatten (n, 1) -> (n,)

    def duration_seconds(self, audio: Any) -> float:
        return len(audio) / self.sample_rate


def _sounddevice() -> Any:
    try:
        import sounddevice as sd
    except (ImportError, OSError) as exc:
        # OSError: PortAudio shared library missing.
        raise VoiceError(
            "audio capture needs sounddevice (pip install; part of the 'voice' extra)",
            kind="backend_missing",
        ) from exc
    return sd
