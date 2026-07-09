"""LLM summarizer builds a merge prompt and returns the model's summary."""

from __future__ import annotations

from collections.abc import Sequence

from assistant.llm.types import ChatMessage, ChatResult, ToolSpec, Usage
from assistant.memory.summarizer import llm_summarizer


class CaptureRouter:
    def __init__(self, reply: str) -> None:
        self.reply = reply
        self.prompt = ""

    async def generate(
        self,
        messages: Sequence[ChatMessage],
        *,
        provider: str | None = None,
        tools: Sequence[ToolSpec] = (),
        max_tokens: int | None = None,
    ) -> ChatResult:
        self.prompt = messages[-1].content
        return ChatResult(
            message=ChatMessage.assistant(self.reply), model="m",
            provider="p", finish_reason="stop", usage=Usage(),
        )


async def test_merges_existing_and_new_turns() -> None:
    router = CaptureRouter("Updated summary: user likes tea.")
    summarize = llm_summarizer(router)  # type: ignore[arg-type]
    dropped = [ChatMessage.user("I like tea"), ChatMessage.assistant("Noted!")]
    result = await summarize("Prior summary.", dropped)

    assert result == "Updated summary: user likes tea."
    assert "Prior summary." in router.prompt
    assert "I like tea" in router.prompt  # dropped turns fed into the prompt
    assert "Noted!" in router.prompt


async def test_handles_empty_existing_summary() -> None:
    router = CaptureRouter("fresh summary")
    summarize = llm_summarizer(router)  # type: ignore[arg-type]
    result = await summarize("", [ChatMessage.user("hello")])
    assert result == "fresh summary"
    assert "(none)" in router.prompt  # empty existing summary rendered explicitly
