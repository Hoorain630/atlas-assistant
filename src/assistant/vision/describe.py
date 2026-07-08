"""Describe-my-screen orchestration.

Sends a screenshot plus its OCR text to a vision-capable model through the
Phase-2 provider layer. The OCR text is always included, so even a
text-only provider produces an OCR-grounded description; a vision model
additionally sees the image.
"""

from __future__ import annotations

from assistant.llm.router import ModelRouter
from assistant.llm.types import ChatMessage, ChatResult, ImageContent

_SYSTEM_PROMPT = (
    "You are a vision assistant describing what is on the user's Windows "
    "screen. You are given a screenshot and the text extracted from it by "
    "OCR. Describe what the user is looking at - the application or window, "
    "the key content, and anything notable or actionable. Be concise and "
    "specific; prefer what you can see over speculation."
)

_MAX_OCR_CHARS = 6000


async def describe_screen(
    router: ModelRouter,
    *,
    image_png: bytes,
    ocr_text: str,
    instruction: str,
    provider: str | None,
    max_tokens: int = 1024,
) -> ChatResult:
    """Ask the model to describe the screenshot given the OCR text."""
    ocr_block = ocr_text.strip()
    if len(ocr_block) > _MAX_OCR_CHARS:
        ocr_block = ocr_block[:_MAX_OCR_CHARS] + "\n... (OCR text truncated)"
    if not ocr_block:
        ocr_block = "(no text was detected on screen)"

    messages = [
        ChatMessage.system(_SYSTEM_PROMPT),
        ChatMessage.user(
            f"{instruction}\n\nOCR text extracted from the screen:\n{ocr_block}",
            images=(ImageContent(data=image_png, media_type="image/png"),),
        ),
    ]
    return await router.generate(messages, provider=provider, max_tokens=max_tokens)
