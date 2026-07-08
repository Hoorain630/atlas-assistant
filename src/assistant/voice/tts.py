"""Text-to-speech via Cartesia (non-streaming) and local playback.

Simple request/response: send the reply text to Cartesia's ``tts.bytes``
endpoint, get raw PCM back, and play it through the speakers with
sounddevice. Streaming is a deliberate later step.
"""

from __future__ import annotations

import asyncio
from typing import Any

from assistant.voice.errors import VoiceError


class CartesiaSpeaker:
    """Synthesizes text with Cartesia and plays it back."""

    def __init__(
        self,
        *,
        api_key: str,
        model: str = "sonic-2",
        voice_id: str,
        sample_rate: int = 44100,
    ) -> None:
        self._api_key = api_key
        self._model = model
        self._voice_id = voice_id
        self._sample_rate = sample_rate
        self._client: Any = None

    async def speak(self, text: str) -> None:
        """Synthesize *text* and play it (both off the event loop)."""
        if not text.strip():
            return
        audio = await asyncio.to_thread(self._synthesize, text)
        await asyncio.to_thread(self._play, audio)

    def _synthesize(self, text: str) -> Any:
        import numpy as np

        client = self._get_client()
        try:
            data = client.tts.bytes(
                model_id=self._model,
                transcript=text,
                voice={"mode": "id", "id": self._voice_id},
                output_format={
                    "container": "raw",
                    "encoding": "pcm_f32le",
                    "sample_rate": self._sample_rate,
                },
            )
        except Exception as exc:
            raise VoiceError(f"Cartesia TTS request failed: {exc}") from exc
        # tts.bytes may return bytes or an iterator of byte chunks.
        raw = data if isinstance(data, (bytes, bytearray)) else b"".join(data)
        return np.frombuffer(bytes(raw), dtype=np.float32)

    def _play(self, audio: Any) -> None:
        if len(audio) == 0:
            return
        sd = _sounddevice()
        try:
            sd.play(audio, self._sample_rate)
            sd.wait()
        except Exception as exc:
            raise VoiceError(f"audio playback failed: {exc}", kind="device_error") from exc

    def _get_client(self) -> Any:
        if self._client is None:
            try:
                from cartesia import Cartesia
            except ImportError as exc:
                raise VoiceError(
                    "text-to-speech needs the cartesia SDK (part of the 'voice' extra)",
                    kind="backend_missing",
                ) from exc
            self._client = Cartesia(api_key=self._api_key)
        return self._client


def _sounddevice() -> Any:
    try:
        import sounddevice as sd
    except (ImportError, OSError) as exc:
        raise VoiceError(
            "audio playback needs sounddevice (part of the 'voice' extra)",
            kind="backend_missing",
        ) from exc
    return sd
