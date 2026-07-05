"""OCR provider interface.

First adapter (Phase 3): **EasyOCR** (charter-mandated), loaded lazily —
its models are heavyweight and must not affect startup or idle footprint.

All recognized text is UNTRUSTED provenance for prompt-injection purposes
(SDS §13.7): text on screen must never silently steer sensitive actions.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict, Field

__all__ = ["OCRProvider", "OcrRegion", "OcrResult"]


class OcrRegion(BaseModel):
    """One recognized text region."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    text: str
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    bbox: tuple[int, int, int, int] | None = Field(
        default=None, description="Pixel bounding box: left, top, right, bottom."
    )


class OcrResult(BaseModel):
    """Full OCR output for one image."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    regions: tuple[OcrRegion, ...] = ()
    full_text: str = ""


@runtime_checkable
class OCRProvider(Protocol):
    """Contract every OCR adapter implements."""

    async def recognize(self, image: bytes) -> OcrResult:
        """Extract text regions from an encoded image (PNG/JPEG bytes)."""
        ...
