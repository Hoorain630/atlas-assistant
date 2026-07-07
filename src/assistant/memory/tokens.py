"""Token estimation for context budgeting.

A heuristic (~4 characters per token for English-ish text) rather than a
real tokenizer: the window serves many providers with different tokenizers,
and budgeting only needs to be approximately right. Keep budgets
conservative; do not use these numbers for billing.
"""

from __future__ import annotations

import json
import math

from assistant.llm.types import ChatMessage

_CHARS_PER_TOKEN = 4
_PER_MESSAGE_OVERHEAD = 4  # role markers and message framing


def estimate_text_tokens(text: str) -> int:
    """Estimated token count of a plain string (0 for empty)."""
    if not text:
        return 0
    return max(1, math.ceil(len(text) / _CHARS_PER_TOKEN))


def estimate_message_tokens(message: ChatMessage) -> int:
    """Estimated token count of one chat message including tool payloads."""
    total = _PER_MESSAGE_OVERHEAD + estimate_text_tokens(message.content)
    for call in message.tool_calls:
        total += estimate_text_tokens(call.name)
        total += estimate_text_tokens(json.dumps(dict(call.arguments)))
    return total
