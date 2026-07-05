"""Speech-to-text provider interface (streaming).

First adapter (next phase): **Cartesia STT**. A local fallback (Whisper-class)
follows, plugging into this same protocol so offline mode degrades gracefully.

Pipeline contract: audio frames in (16 kHz mono PCM by convention of the
future voice pipeline), transcript segments out — partials continuously,
finals on endpointing.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict, Field

__all__ = ["STTProvider", "TranscriptSegment"]


class TranscriptSegment(BaseModel):
    """One streamed recognition result."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    text: str
    is_final: bool = Field(
        default=False,
        description="Partials (False) may be revised; finals (True) are stable.",
    )
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    start_ms: int | None = None
    end_ms: int | None = None


@runtime_checkable
class STTProvider(Protocol):
    """Contract every speech-to-text adapter implements."""

    def transcribe(self, audio: AsyncIterator[bytes]) -> AsyncIterator[TranscriptSegment]:
        """Stream transcript segments for a live audio stream.

        Cancelling the returned iterator must promptly release the session
        (barge-in and wake-timeout both cancel mid-utterance).
        """
        ...
