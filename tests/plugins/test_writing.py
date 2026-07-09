"""Writing assistant plugin."""

from __future__ import annotations

from conftest import FakeRouter

from assistant.plugins.builtin.writing import WritingPlugin


async def test_rewrites_with_instruction() -> None:
    router = FakeRouter("Polished text.")
    plugin = WritingPlugin(router)  # type: ignore[arg-type]
    out = await plugin.execute({"text": "me want good words", "instruction": "make it formal"})
    assert out == "Polished text."
    assert "make it formal" in router.system
    assert router.user == "me want good words"


async def test_default_instruction() -> None:
    router = FakeRouter()
    plugin = WritingPlugin(router)  # type: ignore[arg-type]
    await plugin.execute({"text": "some text"})
    assert "clarity" in router.system  # default instruction applied


async def test_requires_text() -> None:
    plugin = WritingPlugin(FakeRouter())  # type: ignore[arg-type]
    assert (await plugin.execute({})).startswith("ERROR:")
