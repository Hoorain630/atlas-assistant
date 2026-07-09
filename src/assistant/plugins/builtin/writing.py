"""Writing assistant plugin (LLM-backed)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from assistant.plugins.api import Plugin, PluginMetadata, PluginServices
from assistant.plugins.builtin._llm_base import LlmPlugin, require


class WritingPlugin(LlmPlugin):
    metadata = PluginMetadata(
        name="writing_assistant",
        description=(
            "Improve or rewrite text. Provide 'text' and an optional 'instruction' "
            "(e.g. 'make it more formal', 'fix grammar', 'shorten')."
        ),
        permissions=(),
        risk="safe",
    )
    parameters: Mapping[str, Any] = {
        "type": "object",
        "properties": {
            "text": {"type": "string"},
            "instruction": {"type": "string"},
        },
        "required": ["text"],
        "additionalProperties": False,
    }

    def _prompt(self, arguments: Mapping[str, Any]) -> tuple[str, str]:
        instruction = str(arguments.get("instruction") or "improve clarity, grammar, and flow")
        system = (
            "You are a skilled writing assistant. Rewrite the user's text to "
            f"{instruction}, preserving their intent and voice. Output only the revised text."
        )
        return system, require(arguments, "text")


def create_plugin(services: PluginServices) -> Plugin:
    return WritingPlugin(services.llm)
