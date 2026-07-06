"""Preset adapter for Groq.

Groq's API is OpenAI-compatible (``https://api.groq.com/openai/v1``), so
this is a thin preset over :class:`OpenAICompatAdapter` rather than a new
implementation: identical wire logic, Groq's base URL, and the API key read
from ``GROQ_API_KEY`` (overridable per provider via ``api_key_env``).
"""

from __future__ import annotations

from typing import ClassVar

from assistant.llm.adapters.openai_compat import OpenAICompatAdapter


class GroqAdapter(OpenAICompatAdapter):
    """:class:`~assistant.llm.provider.LLMProvider` for Groq (``type: groq``)."""

    _DEFAULT_BASE_URL: ClassVar[str | None] = "https://api.groq.com/openai/v1"
    _DEFAULT_API_KEY_ENV: ClassVar[str | None] = "GROQ_API_KEY"
