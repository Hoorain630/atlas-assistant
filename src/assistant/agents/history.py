"""Rolling conversational history for the agent pipeline (pure, tested).

The pipeline records each completed turn; the coordinator injects a rendered
transcript into the classifier prompt and the dispatched task context, so
follow-ups ("and tomorrow?", "open the second one") carry what they refer to.
In-memory and session-scoped by design - durable history stays in the Phase-3
session store; this is the working context for the *current* conversation.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass

_MAX_ENTRY_CHARS = 600  # keep single verbose answers from eating the budget

CONTEXT_KEY = "history"  # TaskDispatched.context key specialists read


@dataclass(frozen=True)
class Turn:
    user: str
    assistant: str


class TurnHistory:
    """A bounded window of recent (user, assistant) turns."""

    def __init__(self, *, max_turns: int = 6) -> None:
        if max_turns <= 0:
            raise ValueError("max_turns must be positive")
        self._turns: deque[Turn] = deque(maxlen=max_turns)

    def record(self, user: str, assistant: str) -> None:
        user = user.strip()
        assistant = assistant.strip()
        if user or assistant:
            self._turns.append(Turn(_clip(user), _clip(assistant)))

    def clear(self) -> None:
        self._turns.clear()

    @property
    def is_empty(self) -> bool:
        return not self._turns

    def __len__(self) -> int:
        return len(self._turns)

    def render(self) -> str:
        """A compact transcript block, oldest first ('' when empty)."""
        if not self._turns:
            return ""
        lines: list[str] = []
        for turn in self._turns:
            if turn.user:
                lines.append(f"User: {turn.user}")
            if turn.assistant:
                lines.append(f"Assistant: {turn.assistant}")
        return "\n".join(lines)


def context_block(rendered: str) -> str:
    """The system-prompt suffix specialists append when history is present."""
    return (
        "\n\nRecent conversation (for context - the user's message may refer "
        f"back to it):\n{rendered}"
    )


def _clip(text: str) -> str:
    if len(text) <= _MAX_ENTRY_CHARS:
        return text
    return text[: _MAX_ENTRY_CHARS - 1] + "…"
