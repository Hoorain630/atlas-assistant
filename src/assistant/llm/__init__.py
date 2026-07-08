"""Multi-provider LLM abstraction: normalized types, adapters, and the router.

Public surface for the rest of the application:

- :class:`~assistant.llm.router.ModelRouter` - the only entry point callers use
- :mod:`~assistant.llm.types` - provider-neutral chat types
- :class:`~assistant.llm.errors.ProviderError` - the only error callers catch

Vendor SDKs (``anthropic``, ``openai``) are imported exclusively inside
``assistant.llm.adapters``.
"""

from assistant.llm.errors import ProviderError
from assistant.llm.events import LLMRequestCompleted, LLMRequestFailed
from assistant.llm.provider import LLMProvider
from assistant.llm.router import ModelRouter
from assistant.llm.types import (
    ChatChunk,
    ChatMessage,
    ChatResult,
    FinishReason,
    ImageContent,
    Role,
    ToolCall,
    ToolSpec,
    Usage,
)

__all__ = [
    "ChatChunk",
    "ChatMessage",
    "ChatResult",
    "FinishReason",
    "ImageContent",
    "LLMProvider",
    "LLMRequestCompleted",
    "LLMRequestFailed",
    "ModelRouter",
    "ProviderError",
    "Role",
    "ToolCall",
    "ToolSpec",
    "Usage",
]
