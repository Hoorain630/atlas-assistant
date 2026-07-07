"""Provider adapters and the type-to-factory registry.

Adding a provider *type* (e.g. Gemini) means: write one adapter module
implementing :class:`~assistant.llm.provider.LLMProvider`, then add one
entry to :data:`PROVIDER_FACTORIES`. Adding another *instance* of an
existing type (Groq, OpenRouter, Ollama, LM Studio via ``openai_compat``)
is purely a ``config.yaml`` edit.
"""

from __future__ import annotations

from collections.abc import Callable

from assistant.core.config import LLMProviderSettings
from assistant.llm.adapters.anthropic import AnthropicAdapter
from assistant.llm.adapters.gemini import GeminiAdapter
from assistant.llm.adapters.groq import GroqAdapter
from assistant.llm.adapters.ollama import OllamaAdapter
from assistant.llm.adapters.openai_compat import OpenAICompatAdapter
from assistant.llm.adapters.xai import XAIAdapter
from assistant.llm.provider import LLMProvider

ProviderFactory = Callable[[str, LLMProviderSettings], LLMProvider]
"""Builds a provider from its config name and settings."""

PROVIDER_FACTORIES: dict[str, ProviderFactory] = {
    "anthropic": AnthropicAdapter.from_settings,
    "gemini": GeminiAdapter.from_settings,
    "groq": GroqAdapter.from_settings,
    "ollama": OllamaAdapter.from_settings,
    "openai_compat": OpenAICompatAdapter.from_settings,
    "xai": XAIAdapter.from_settings,
}

__all__ = [
    "PROVIDER_FACTORIES",
    "AnthropicAdapter",
    "GeminiAdapter",
    "GroqAdapter",
    "OllamaAdapter",
    "OpenAICompatAdapter",
    "ProviderFactory",
    "XAIAdapter",
]
