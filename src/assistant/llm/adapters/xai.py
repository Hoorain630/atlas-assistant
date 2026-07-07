"""Preset adapter for xAI (Grok).

xAI's API is OpenAI-compatible (``https://api.x.ai/v1``), so this is a thin
preset over :class:`OpenAICompatAdapter`: identical wire logic, xAI's base
URL, and the API key read from ``XAI_API_KEY`` (overridable per provider via
``api_key_env``). Not to be confused with Groq (``groq.py``) - different
company, different keys (``xai-...`` vs ``gsk_...``).
"""

from __future__ import annotations

from typing import ClassVar

from assistant.llm.adapters.openai_compat import OpenAICompatAdapter


class XAIAdapter(OpenAICompatAdapter):
    """:class:`~assistant.llm.provider.LLMProvider` for xAI Grok (``type: xai``)."""

    _DEFAULT_BASE_URL: ClassVar[str | None] = "https://api.x.ai/v1"
    _DEFAULT_API_KEY_ENV: ClassVar[str | None] = "XAI_API_KEY"
