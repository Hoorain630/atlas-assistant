"""Barge-in: stop the assistant the moment the user starts talking.

While TTS is playing, a lightweight webrtcvad monitor listens on the mic;
once it sees sustained speech it sets a stop event that cuts playback. The
debounce (require several consecutive speech frames) reduces false trips
from the assistant's own voice leaking through the speakers - though without
acoustic echo cancellation, speakers can still self-trigger, so barge-in is
configurable and headphones are recommended.
"""

from __future__ import annotations

import threading
from typing import Any

from loguru import logger

from assistant.voice.errors import VoiceError

_FRAME_MS = 20  # webrtcvad accepts 10/20/30 ms frames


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
    """Runs during playback; sets the stop event when the user speaks."""

    def __init__(self, *, sample_rate: int = 16000, aggressiveness: int = 2) -> None:
        self._sample_rate = sample_rate
        self._aggressiveness = aggressiveness
        self._frame_len = int(sample_rate * _FRAME_MS / 1000)
        self._stream: Any = None
        self._gate = SpeechGate()
        self._trigger: threading.Event | None = None

    def start(self, trigger: threading.Event) -> None:
        """Begin listening; set *trigger* on sustained speech."""
        sd = _sounddevice()
        vad = _vad(self._aggressiveness)
        self._gate.reset()
        self._trigger = trigger

        def _callback(indata: Any, _frames: int, _time: Any, _status: Any) -> None:
            if self._trigger is None or self._trigger.is_set():
                return
            try:
                is_speech = vad.is_speech(bytes(indata), self._sample_rate)
            except Exception:
                return  # malformed frame length; ignore
            if self._gate.feed(is_speech):
                logger.debug("barge-in: user speech detected during playback")
                self._trigger.set()

        try:
            self._stream = sd.RawInputStream(
                samplerate=self._sample_rate,
                channels=1,
                dtype="int16",
                blocksize=self._frame_len,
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
