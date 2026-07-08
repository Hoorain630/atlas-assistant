"""describe_screen orchestration: image + OCR text reach the provider layer."""

from __future__ import annotations

from collections.abc import Sequence

from assistant.llm.types import ChatMessage, ChatResult, ToolSpec, Usage
from assistant.vision.describe import describe_screen


class FakeRouter:
    """Records the messages it is asked to generate from."""

    def __init__(self, reply: str = "You are looking at a code editor.") -> None:
        self.reply = reply
        self.messages: list[ChatMessage] = []
        self.provider: str | None = None

    async def generate(
        self,
        messages: Sequence[ChatMessage],
        *,
        provider: str | None = None,
        tools: Sequence[ToolSpec] = (),
        max_tokens: int | None = None,
    ) -> ChatResult:
        self.messages = list(messages)
        self.provider = provider
        return ChatResult(
            message=ChatMessage.assistant(self.reply),
            model="fake",
            provider="fake",
            finish_reason="stop",
            usage=Usage(),
        )


async def test_describe_attaches_image_and_ocr_text() -> None:
    router = FakeRouter()
    result = await describe_screen(
        router,  # type: ignore[arg-type]
        image_png=b"PNGBYTES",
        ocr_text="def main():\n    pass",
        instruction="What am I coding?",
        provider="gemini",
    )

    assert result.message.content == "You are looking at a code editor."
    assert router.provider == "gemini"

    user_msg = router.messages[-1]
    assert user_msg.role == "user"
    assert "What am I coding?" in user_msg.content
    assert "def main()" in user_msg.content  # OCR text is included
    assert len(user_msg.images) == 1
    assert user_msg.images[0].data == b"PNGBYTES"
    assert user_msg.images[0].media_type == "image/png"


async def test_describe_notes_when_no_text_detected() -> None:
    router = FakeRouter()
    await describe_screen(
        router,  # type: ignore[arg-type]
        image_png=b"PNG",
        ocr_text="   ",
        instruction="Describe",
        provider=None,
    )
    assert "no text was detected" in router.messages[-1].content
