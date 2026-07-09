"""Meeting-notes plugin: structured notes from a transcript (LLM-backed)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from assistant.plugins.api import Plugin, PluginMetadata, PluginServices
from assistant.plugins.builtin._llm_base import LlmPlugin, require


class MeetingNotesPlugin(LlmPlugin):
    metadata = PluginMetadata(
        name="meeting_notes",
        description=(
            "Turn a meeting transcript or rough notes into structured notes. "
            "Provide 'transcript'."
        ),
        permissions=(),
        risk="safe",
    )
    parameters: Mapping[str, Any] = {
        "type": "object",
        "properties": {"transcript": {"type": "string"}},
        "required": ["transcript"],
        "additionalProperties": False,
    }

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, max_tokens=1200, **kwargs)

    def _prompt(self, arguments: Mapping[str, Any]) -> tuple[str, str]:
        system = (
            "You turn meeting transcripts into concise, structured notes with these sections: "
            "**Summary** (2-3 sentences), **Key decisions**, **Action items** (with owners and "
            "due dates when mentioned), and **Open questions**. Use only what's in the "
            "transcript; don't invent details."
        )
        return system, require(arguments, "transcript")


def create_plugin(services: PluginServices) -> Plugin:
    return MeetingNotesPlugin(services.llm)
