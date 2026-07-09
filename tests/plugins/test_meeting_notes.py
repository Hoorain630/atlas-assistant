"""Meeting notes plugin."""

from __future__ import annotations

from conftest import FakeRouter

from assistant.plugins.builtin.meeting_notes import MeetingNotesPlugin


async def test_structures_transcript() -> None:
    router = FakeRouter("**Summary**\n...\n**Action items**\n...")
    plugin = MeetingNotesPlugin(router)  # type: ignore[arg-type]
    out = await plugin.execute({"transcript": "Alice: ship on Friday. Bob: I'll handle QA."})
    assert "Summary" in out
    assert "Action items" in router.system
    assert "ship on Friday" in router.user


async def test_requires_transcript() -> None:
    plugin = MeetingNotesPlugin(FakeRouter())  # type: ignore[arg-type]
    assert (await plugin.execute({})).startswith("ERROR:")
