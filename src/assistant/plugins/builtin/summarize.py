"""Summarization plugin (LLM-backed)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from assistant.plugins.api import Plugin, PluginMetadata, PluginServices
from assistant.plugins.builtin._llm_base import LlmPlugin, require

_LENGTHS = {
    "short": "in 1-2 sentences",
    "medium": "in a short paragraph",
    "long": "in a few paragraphs covering the key points",
}


class SummarizePlugin(LlmPlugin):
    metadata = PluginMetadata(
        name="summarize",
        description="Summarize text. Provide 'text' and optional 'length' (short|medium|long).",
        permissions=(),
        risk="safe",
    )
    parameters: Mapping[str, Any] = {
        "type": "object",
        "properties": {
            "text": {"type": "string"},
            "length": {"type": "string", "enum": ["short", "medium", "long"]},
        },
        "required": ["text"],
        "additionalProperties": False,
    }

    def _prompt(self, arguments: Mapping[str, Any]) -> tuple[str, str]:
        length = _LENGTHS.get(str(arguments.get("length") or "medium"), _LENGTHS["medium"])
        system = (
            f"You are a summarization assistant. Summarize the user's text {length}. Be "
            "faithful and neutral; don't add information. Output only the summary."
        )
        return system, require(arguments, "text")


def create_plugin(services: PluginServices) -> Plugin:
    return SummarizePlugin(services.llm)
