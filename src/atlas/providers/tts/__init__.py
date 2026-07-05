"""Text-to-speech provider interface (streaming, interruptible).

First adapter (next phase): **Cartesia TTS** (charter-mandated primary).
A local fallback (Piper-class) follows on the same protocol.

Latency contract: synthesis is sentence-chunked — audio for sentence 1
streams while sentence 2 renders (SDS §10.8); playback must be able to
begin on the first chunk. Interruption contract: cancelling the iterator
is barge-in; adapters must stop synthesis promptly and cleanly.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict, Field

__all__ = ["AudioChunk", "SpeechRequest", "TTSProvider"]


class SpeechRequest(BaseModel):
    """One utterance (typically a sentence) to synthesize."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    text: str
    voice: str | None = Field(default=None, description="Vendor voice id; None = configured.")
    speed: float | None = Field(default=None, gt=0.0)


class AudioChunk(BaseModel):
    """One streamed audio increment."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    data: bytes
    sample_rate: int = 24000
    final: bool = False


@runtime_checkable
class TTSProvider(Protocol):
    """Contract every text-to-speech adapter implements."""

    def synthesize(self, requests: AsyncIterator[SpeechRequest]) -> AsyncIterator[AudioChunk]:
        """Stream audio for a stream of utterances (pipelined for low latency)."""
        ...
