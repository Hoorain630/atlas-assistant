"""Email drafting plugin (LLM-backed)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from assistant.plugins.api import Plugin, PluginMetadata, PluginServices
from assistant.plugins.builtin._llm_base import LlmPlugin, require


class EmailDraftPlugin(LlmPlugin):
    metadata = PluginMetadata(
        name="email_draft",
        description=(
            "Draft an email. Provide 'about' (what to say / key points); optional "
            "'recipient', 'tone' (e.g. formal, friendly), and 'sender'."
        ),
        permissions=(),
        risk="safe",
    )
    parameters: Mapping[str, Any] = {
        "type": "object",
        "properties": {
            "about": {"type": "string"},
            "recipient": {"type": "string"},
            "tone": {"type": "string"},
            "sender": {"type": "string"},
        },
        "required": ["about"],
        "additionalProperties": False,
    }

    def _prompt(self, arguments: Mapping[str, Any]) -> tuple[str, str]:
        tone = str(arguments.get("tone") or "professional and friendly")
        system = (
            f"You are an email-writing assistant. Draft a clear, well-structured email in a "
            f"{tone} tone. Include a subject line, greeting, body, and sign-off. Output only "
            "the email."
        )
        parts = [f"What the email should say: {require(arguments, 'about')}"]
        if arguments.get("recipient"):
            parts.append(f"Recipient: {arguments['recipient']}")
        if arguments.get("sender"):
            parts.append(f"From: {arguments['sender']}")
        return system, "\n".join(parts)


def create_plugin(services: PluginServices) -> Plugin:
    return EmailDraftPlugin(services.llm)
