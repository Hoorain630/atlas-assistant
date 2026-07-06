"""Preset adapter for a local Ollama server.

Ollama exposes an OpenAI-compatible endpoint (``http://localhost:11434/v1``
by default), so this is a thin preset over :class:`OpenAICompatAdapter`:
identical wire logic, Ollama's default base URL, and **no API key
requirement** - when no ``api_key_env`` is configured, a placeholder is
sent and the local server ignores it. Point ``base_url`` at another host
to use a remote Ollama; set ``api_key_env`` only if a proxy in front of it
demands a token.
"""

from __future__ import annotations

from typing import ClassVar

from assistant.llm.adapters.openai_compat import OpenAICompatAdapter


class OllamaAdapter(OpenAICompatAdapter):
    """:class:`~assistant.llm.provider.LLMProvider` for Ollama (``type: ollama``)."""

    _DEFAULT_BASE_URL: ClassVar[str | None] = "http://localhost:11434/v1"
    _DEFAULT_API_KEY_ENV: ClassVar[str | None] = None  # local server: no key needed
