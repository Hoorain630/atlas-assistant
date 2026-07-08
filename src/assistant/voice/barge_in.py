"""Barge-in: stop the assistant the moment the user (not its own echo) speaks.

While TTS plays, the monitor captures the mic, runs it through the echo
canceller against the reference (what's being played), and runs VAD on the
*cleaned* signal - so the assistant's own voice coming back through the
speakers no longer trips the interrupt. A debounce (N consecutive speech
frames) further guards against residual echo. If no AEC backend is present,
the caller disables barge-in entirely (same as ``barge_in: false``).
"""

from __future__ import annotations

import threading
from typing import Any

from loguru import logger

from assistant.voice.aec import EchoCanceller, ReferenceTap
from assistant.voice.errors import VoiceError


class SpeechGate:
    """Debounced speech decision: trips after N consecutive speech frames. Pure."""

    def __init__(self, required_frames: int = 6) -> None:
        self._required = required_frames
        self._run = 0

    def feed(self, is_speech: bool) -> bool:
        self._run = self._run + 1 if is_speech else 0
        return self._run >= self._required

    def reset(self) -> None:
        self._run = 0


class BargeInMonitor:
    """Echo-cancelled barge-in: mic -> AEC(reference) -> VAD -> stop event."""

    def __init__(
        self,
        echo_canceller: EchoCanceller,
        *,
        aggressiveness: int = 2,
        required_frames: int = 6,
    ) -> None:
        self._aec = echo_canceller
        self.sample_rate = echo_canceller.sample_rate
        self._frame = echo_canceller.frame_size
        self._aggressiveness = aggressiveness
        self._gate = SpeechGate(required_frames)
        self._stream: Any = None
        self._trigger: threading.Event | None = None
        self._reference: ReferenceTap | None = None

    def start(self, trigger: threading.Event, reference: ReferenceTap) -> None:
        """Listen on the mic; set *trigger* when the user speaks over the TTS."""
        import numpy as np

        sd = _sounddevice()
        vad = _vad(self._aggressiveness)
        self._gate.reset()
        self._trigger = trigger
        self._reference = reference

        def _callback(indata: Any, _frames: int, _time: Any, _status: Any) -> None:
            if self._trigger is None or self._trigger.is_set() or self._reference is None:
                return
            mic = np.frombuffer(bytes(indata), dtype=np.int16)
            if mic.shape[0] != self._frame:
                return
            far = self._reference.pull(self._frame)
            try:
                self._aec.process_reference(far)
                cleaned = self._aec.process_capture(mic)
                is_speech = vad.is_speech(cleaned.tobytes(), self.sample_rate)
            except Exception:
                return  # never let a bad frame crash the audio thread
            if self._gate.feed(is_speech):
                logger.debug("barge-in: user speech detected (echo-cancelled)")
                self._trigger.set()

        try:
            self._stream = sd.RawInputStream(
                samplerate=self.sample_rate,
                channels=1,
                dtype="int16",
                blocksize=self._frame,
                callback=_callback,
            )
            self._stream.start()
        except Exception as exc:
            self._stream = None
            raise VoiceError(
                f"could not open the barge-in monitor: {exc}", kind="device_error"
            ) from exc

    def stop(self) -> None:
        self._trigger = None
        self._reference = None
        if self._stream is not None:
            try:
                self._stream.stop()
                self._stream.close()
            finally:
                self._stream = None


def _vad(aggressiveness: int) -> Any:
    try:
        import webrtcvad
    except ImportError as exc:
        raise VoiceError(
            "barge-in needs webrtcvad (part of the 'voice-streaming' extra)",
            kind="backend_missing",
        ) from exc
    return webrtcvad.Vad(aggressiveness)


def _sounddevice() -> Any:
    try:
        import sounddevice as sd
    except (ImportError, OSError) as exc:
        raise VoiceError(
            "barge-in needs sounddevice (part of the 'voice' extra)", kind="backend_missing"
        ) from exc
    return sd
