"""Streaming capture: wake word + VAD endpointing + partial transcripts.

Wraps RealtimeSTT (faster-whisper + Silero/WebRTC VAD + Porcupine/
openWakeWord) behind a small :class:`SpeechListener` interface so the
pipeline can be tested with a fake. RealtimeSTT is the maintained,
purpose-built engine for low-latency partial STT with wake-word gating;
Porcupine gives the lowest idle CPU (the reason it's the default).

Wake-word note: no engine ships every requested word. Porcupine has
built-in "jarvis" and "computer"; "atlas"/"assistant" need a custom keyword
file, so they're logged as inactive unless the engine supports them.
"""

from __future__ import annotations

import asyncio
import logging
import os
from collections.abc import Callable
from typing import Any, Protocol

from loguru import logger

from assistant.core.config import VoiceSettings
from assistant.voice.errors import VoiceError

# Porcupine's free built-in keywords (2026).
_PORCUPINE_BUILTIN = frozenset(
    {
        "alexa", "americano", "blueberry", "bumblebee", "computer", "grapefruit",
        "grasshopper", "hey google", "hey siri", "jarvis", "ok google", "picovoice",
        "porcupine", "terminator",
    }
)

# OpenWakeWord's default bundled models (loaded when no model paths are given).
_OWW_DEFAULT_MODELS = frozenset({"alexa", "hey_mycroft", "hey_jarvis", "hey_rhasspy"})
# Friendly wake word -> OpenWakeWord model name.
_OWW_ALIASES = {
    "jarvis": "hey_jarvis",
    "mycroft": "hey_mycroft",
    "rhasspy": "hey_rhasspy",
    "alexa": "alexa",
}


class SpeechListener(Protocol):
    """Blocks until one wake-word-gated utterance; streams partials meanwhile."""

    async def listen(self, on_partial: Callable[[str], None]) -> str: ...
    def wakeup(self) -> None: ...
    def shutdown(self) -> None: ...


def active_wake_words(engine: str, wake_words: tuple[str, ...]) -> tuple[list[str], list[str]]:
    """Split configured wake words into (active, inactive) for *engine*. Pure.

    Returns the friendly words that the engine can actually detect, plus the
    ones it can't (which need a custom model). OpenWakeWord ships 'jarvis';
    Porcupine has 'jarvis' and 'computer'.
    """
    supported = _PORCUPINE_BUILTIN if engine == "pvporcupine" else _OWW_DEFAULT_MODELS
    active: list[str] = []
    inactive: list[str] = []
    for word in wake_words:
        model = _OWW_ALIASES.get(word.lower(), word.lower())
        if word.lower() in supported or model in supported:
            active.append(word)
        else:
            inactive.append(word)
    return (active, inactive)


class RealtimeSttListener:
    """RealtimeSTT-backed listener: wake word -> record (VAD) -> final text."""

    def __init__(self, *, voice: VoiceSettings, picovoice_key: str | None) -> None:
        self._voice = voice
        self._picovoice_key = picovoice_key
        self._recorder: Any = None
        self._on_partial: Callable[[str], None] | None = None

    def start(self) -> list[str]:
        """Build the recorder (loads models). Returns the active wake words."""
        active, inactive = active_wake_words(self._voice.wake_word_engine, self._voice.wake_words)
        if inactive:
            logger.warning(
                "Wake words {} are not built into '{}' - inactive (need a custom keyword file)",
                inactive,
                self._voice.wake_word_engine,
            )
        if not active:
            raise VoiceError(
                f"none of the configured wake words work with '{self._voice.wake_word_engine}'",
                kind="backend_error",
            )
        engine_kwargs: dict[str, Any] = {"wakeword_backend": self._voice.wake_word_engine}
        if self._voice.wake_word_engine == "pvporcupine":
            if not self._picovoice_key:
                raise VoiceError(
                    "Porcupine wake words need a free PICOVOICE_ACCESS_KEY "
                    "(console.picovoice.ai) - or set voice.wake_word_engine: openwakeword",
                    kind="auth",
                )
            os.environ.setdefault("PICOVOICE_ACCESS_KEY", self._picovoice_key)
            engine_kwargs["wake_words"] = ",".join(active)
        else:  # openwakeword - no key; None loads the bundled models (incl. hey_jarvis)
            engine_kwargs["openwakeword_model_paths"] = None
            engine_kwargs["openwakeword_inference_framework"] = "onnx"

        recorder_cls = _recorder_class()
        try:
            self._recorder = recorder_cls(
                model=self._voice.stt_model,
                language=self._voice.stt_language or "",
                compute_type=self._voice.stt_compute_type,
                device=self._voice.stt_device,
                wake_words_sensitivity=self._voice.wake_word_sensitivity,
                on_wakeword_detected=self._on_wake,
                enable_realtime_transcription=True,
                # Partials run continuously - a big model here saturates a CPU
                # (the final pass below still uses the full stt_model).
                realtime_model_type=self._voice.stt_realtime_model,
                on_realtime_transcription_update=self._forward_partial,
                post_speech_silence_duration=self._voice.silence_after_speech,
                # After wakeup() (the follow-up window) this bounds how long we
                # wait for speech before reverting to wake-word gating.
                wake_word_timeout=self._voice.follow_up_window or 5.0,
                spinner=False,
                use_microphone=True,
                level=logging.WARNING,
                **engine_kwargs,
            )
        except VoiceError:
            raise
        except Exception as exc:
            raise VoiceError(f"could not start the streaming recorder: {exc}") from exc
        return active

    async def listen(self, on_partial: Callable[[str], None]) -> str:
        if self._recorder is None:
            self.start()
        self._on_partial = on_partial
        try:
            text = await asyncio.to_thread(self._recorder.text)
        except Exception as exc:
            raise VoiceError(f"streaming transcription failed: {exc}") from exc
        return (text or "").strip()

    def wakeup(self) -> None:
        """Open the follow-up window: listen as if the wake word was spoken.

        Called after a reply so the user can answer back without re-waking.
        No-op when disabled (follow_up_window: 0) or before start().
        """
        if self._voice.follow_up_window <= 0 or self._recorder is None:
            return
        with _suppress():
            self._recorder.wakeup()
            logger.debug("follow-up window open ({}s)", self._voice.follow_up_window)

    def shutdown(self) -> None:
        if self._recorder is not None:
            with _suppress():
                self._recorder.shutdown()
            self._recorder = None

    def _forward_partial(self, text: str) -> None:
        if self._on_partial and text:
            with _suppress():
                self._on_partial(text)

    def _on_wake(self) -> None:
        logger.info("wake word detected")


class _suppress:
    def __enter__(self) -> None:
        return None

    def __exit__(self, *exc: object) -> bool:
        return True


def _recorder_class() -> Any:
    try:
        from RealtimeSTT import AudioToTextRecorder
    except ImportError as exc:
        raise VoiceError(
            "streaming mode needs RealtimeSTT (pip install; the 'voice-streaming' extra)",
            kind="backend_missing",
        ) from exc
    return AudioToTextRecorder
