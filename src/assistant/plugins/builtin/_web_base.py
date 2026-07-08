"""Shared base for web-facing plugins: funnel WebError into ERROR results."""

from __future__ import annotations

from abc import abstractmethod
from collections.abc import Mapping
from typing import Any

from assistant.web.errors import WebError


class WebPlugin:
    """Base that turns expected :class:`WebError`s into ``"ERROR: ..."`` results.

    Concrete plugins define ``metadata``/``parameters`` and implement
    :meth:`_run`. Unexpected exceptions propagate for the registry to isolate.
    """

    async def execute(self, arguments: Mapping[str, Any]) -> str:
        try:
            return await self._run(arguments)
        except WebError as exc:
            return f"ERROR: {exc}"

    @abstractmethod
    async def _run(self, arguments: Mapping[str, Any]) -> str: ...


def require_str(arguments: Mapping[str, Any], key: str) -> str:
    value = arguments.get(key)
    if not isinstance(value, str) or not value.strip():
        raise WebError(f"missing or empty '{key}'", kind="invalid_input")
    return value.strip()
