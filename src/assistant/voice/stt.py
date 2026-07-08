"""Local speech-to-text with faster-whisper (CTranslate2).

Chosen per ARCHITECTURE.md: faster-whisper runs Whisper via CTranslate2,
fully local/offline, with int8 CPU quantization so it works without a GPU.
The model loads once (``load()``, called eagerly at startup so the first
utterance isn't slow) and transcription runs off the event loop.
"""

from __future__ import annotations

import asyncio
from typing import Any

from loguru import logger

from assistant.voice.errors import VoiceError


class WhisperTranscriber:
    """Transcribes mono float32 16 kHz audio to text via faster-whisper."""

    def __init__(
        self,
        *,
        model: str = "small",
        device: str = "auto",
        compute_type: str = "int8",
        language: str | None = None,
    ) -> None:
        self._model_name = model
        self._device = device
        self._compute_type = compute_type
        self._language = language
        self._model: Any = None

    def load(self) -> None:
        """Load the Whisper model (blocking; call once at startup)."""
        if self._model is not None:
            return
        try:
            from faster_whisper import WhisperModel
        except ImportError as exc:
            raise VoiceError(
                "speech-to-text needs faster-whisper (part of the 'voice' extra)",
                kind="backend_missing",
            ) from exc
        try:
            self._model = WhisperModel(
                self._model_name, device=self._device, compute_type=self._compute_type
            )
        except Exception as exc:
            raise VoiceError(
                f"could not load the Whisper model '{self._model_name}': {exc}"
            ) from exc
        logger.info(
            "Whisper model '{}' loaded (device={}, compute={})",
            self._model_name,
            self._device,
            self._compute_type,
        )

    async def transcribe(self, audio: Any) -> str:
        """Transcribe captured audio to text (runs off the event loop)."""
        if len(audio) == 0:
            return ""
        return await asyncio.to_thread(self._transcribe_sync, audio)

    def _transcribe_sync(self, audio: Any) -> str:
        if self._model is None:
            self.load()
        try:
            segments, _info = self._model.transcribe(audio, language=self._language)
            text = " ".join(segment.text.strip() for segment in segments)
        except Exception as exc:
            raise VoiceError(f"transcription failed: {exc}") from exc
        return text.strip()
