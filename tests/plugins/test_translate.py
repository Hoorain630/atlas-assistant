"""Translate plugin."""

from __future__ import annotations

from conftest import FakeRouter

from assistant.plugins.builtin.translate import TranslatePlugin


async def test_translates() -> None:
    router = FakeRouter("Bonjour le monde")
    plugin = TranslatePlugin(router)  # type: ignore[arg-type]
    out = await plugin.execute({"text": "Hello world", "target_language": "French"})
    assert out == "Bonjour le monde"
    assert "French" in router.system
    assert router.user == "Hello world"


async def test_requires_text_and_target() -> None:
    plugin = TranslatePlugin(FakeRouter())  # type: ignore[arg-type]
    assert (await plugin.execute({"text": "Hi"})).startswith("ERROR:")
    assert (await plugin.execute({"target_language": "German"})).startswith("ERROR:")
