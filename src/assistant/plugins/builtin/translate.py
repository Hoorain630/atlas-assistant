"""Translation plugin (LLM-backed)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from assistant.plugins.api import Plugin, PluginMetadata, PluginServices
from assistant.plugins.builtin._llm_base import LlmPlugin, require


class TranslatePlugin(LlmPlugin):
    metadata = PluginMetadata(
        name="translate",
        description="Translate text into a target language. Provide 'text' and 'target_language'.",
        permissions=(),
        risk="safe",
    )
    parameters: Mapping[str, Any] = {
        "type": "object",
        "properties": {
            "text": {"type": "string"},
            "target_language": {"type": "string"},
        },
        "required": ["text", "target_language"],
        "additionalProperties": False,
    }

    def _prompt(self, arguments: Mapping[str, Any]) -> tuple[str, str]:
        target = require(arguments, "target_language")
        system = (
            f"You are a professional translator. Translate the user's text into {target}, "
            "preserving tone and meaning. Output only the translation, nothing else."
        )
        return system, require(arguments, "text")


def create_plugin(services: PluginServices) -> Plugin:
    return TranslatePlugin(services.llm)
