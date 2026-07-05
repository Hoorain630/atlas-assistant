"""Common contract every provider adapter satisfies, regardless of kind."""

from __future__ import annotations

from enum import StrEnum
from typing import Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict, Field


class ProviderKind(StrEnum):
    """Categories of external integration Atlas abstracts."""

    AI = "ai"
    STT = "stt"
    TTS = "tts"
    BROWSER = "browser"
    OCR = "ocr"
    VISION = "vision"
    STORAGE = "storage"


class ProviderInfo(BaseModel):
    """Static identity and traits of one provider adapter."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    provider_id: str = Field(pattern=r"^[a-z0-9][a-z0-9._-]*$", description="e.g. 'cartesia'.")
    kind: ProviderKind
    display_name: str
    requires_network: bool = Field(
        default=True, description="False for fully local providers (Ollama, EasyOCR, ...)."
    )
    notes: str = ""


@runtime_checkable
class Provider(Protocol):
    """Base contract: identity plus lifecycle hooks for connection warm-up.

    Kind-specific protocols (AIProvider, STTProvider, ...) extend this
    conceptually; failover chains and per-task routing operate on these
    interfaces only (SDS §11.3).
    """

    @property
    def info(self) -> ProviderInfo:
        """Static provider identity."""
        ...

    async def open(self) -> None:
        """Prepare the provider (auth, connection pools); idempotent."""
        ...

    async def close(self) -> None:
        """Release provider resources; must never raise."""
        ...
