"""Email drafting plugin."""

from __future__ import annotations

from conftest import FakeRouter

from assistant.plugins.builtin.email_draft import EmailDraftPlugin


async def test_drafts_with_details() -> None:
    router = FakeRouter("Subject: Hello\n\nHi Sam,\n...")
    plugin = EmailDraftPlugin(router)  # type: ignore[arg-type]
    out = await plugin.execute(
        {"about": "reschedule our meeting", "recipient": "Sam", "tone": "formal"}
    )
    assert out.startswith("Subject:")
    assert "formal" in router.system
    assert "reschedule our meeting" in router.user
    assert "Sam" in router.user


async def test_requires_about() -> None:
    plugin = EmailDraftPlugin(FakeRouter())  # type: ignore[arg-type]
    assert (await plugin.execute({"recipient": "Sam"})).startswith("ERROR:")
