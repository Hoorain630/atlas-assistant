"""Base for thin LLM-backed plugins: build a prompt, call the router, return text."""

from __future__ import annotations

from abc import abstractmethod
from collections.abc import Mapping
from typing import Any

from assistant.llm.router import ModelRouter
from assistant.llm.types import ChatMessage


class LlmPlugin:
    """Concrete plugins define ``metadata``/``parameters`` and :meth:`_prompt`.

    ``_prompt`` returns ``(system, user)`` and may raise ``ValueError`` for bad
    input, which becomes an ``"ERROR: ..."`` result.
    """

    def __init__(
        self, router: ModelRouter, *, provider: str | None = None, max_tokens: int = 800
    ) -> None:
        self._router = router
        self._provider = provider
        self._max_tokens = max_tokens

    async def execute(self, arguments: Mapping[str, Any]) -> str:
        try:
            system, user = self._prompt(arguments)
        except ValueError as exc:
            return f"ERROR: {exc}"
        result = await self._router.generate(
            [ChatMessage.system(system), ChatMessage.user(user)],
            provider=self._provider,
            max_tokens=self._max_tokens,
        )
        return result.message.content

    @abstractmethod
    def _prompt(self, arguments: Mapping[str, Any]) -> tuple[str, str]: ...


def require(arguments: Mapping[str, Any], key: str) -> str:
    value = arguments.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"missing or empty '{key}'")
    return value.strip()
