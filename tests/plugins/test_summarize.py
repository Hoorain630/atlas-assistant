"""Summarize plugin."""

from __future__ import annotations

from conftest import FakeRouter

from assistant.plugins.builtin.summarize import SummarizePlugin


async def test_summarizes_with_length() -> None:
    router = FakeRouter("A short summary.")
    plugin = SummarizePlugin(router)  # type: ignore[arg-type]
    out = await plugin.execute({"text": "long article ...", "length": "short"})
    assert out == "A short summary."
    assert "1-2 sentences" in router.system
    assert router.user == "long article ..."


async def test_defaults_to_medium() -> None:
    router = FakeRouter()
    plugin = SummarizePlugin(router)  # type: ignore[arg-type]
    await plugin.execute({"text": "content"})
    assert "short paragraph" in router.system


async def test_requires_text() -> None:
    plugin = SummarizePlugin(FakeRouter())  # type: ignore[arg-type]
    assert (await plugin.execute({})).startswith("ERROR:")
