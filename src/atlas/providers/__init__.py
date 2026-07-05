"""Providers layer: every external integration behind a common interface.

Rule (charter E4): vendor SDK imports are allowed **only** inside that
vendor's adapter module within the matching provider package. Nothing
provider-specific may leak into the rest of Atlas — business code depends
on the protocols defined in each subpackage, never on a vendor.

Planned first adapters:
    * ``providers/ai``      -> OpenAI (charter-mandated initial AI provider)
    * ``providers/stt``     -> Cartesia streaming speech-to-text
    * ``providers/tts``     -> Cartesia streaming text-to-speech
    * ``providers/browser`` -> Playwright
    * ``providers/ocr``     -> EasyOCR
    * ``providers/vision``  -> OpenCV (+ future VLM)
    * ``providers/storage`` -> ChromaDB (vectors), SQLite (documents)
"""

from atlas.providers.base import Provider, ProviderInfo, ProviderKind

__all__ = ["Provider", "ProviderInfo", "ProviderKind"]
