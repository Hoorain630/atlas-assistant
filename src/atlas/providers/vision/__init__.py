"""Vision provider interface: image and screen understanding.

Planned adapters (Phase 3): **OpenCV** for deterministic analysis
(template matching, element location, preprocessing for OCR) and a
VLM-backed adapter (via the AI provider layer) for semantic understanding.

Vision output is UNTRUSTED provenance (SDS §13.7).
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict, Field

__all__ = ["VisionAnalysis", "VisionProvider"]


class VisionAnalysis(BaseModel):
    """Structured result of analyzing one image."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    description: str = Field(default="", description="Human-readable summary.")
    data: Mapping[str, Any] = Field(
        default_factory=dict, description="Adapter-specific structured findings."
    )


@runtime_checkable
class VisionProvider(Protocol):
    """Contract every vision adapter implements."""

    async def analyze(self, image: bytes, instruction: str) -> VisionAnalysis:
        """Analyze an encoded image according to ``instruction``."""
        ...
