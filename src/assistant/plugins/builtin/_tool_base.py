"""Base for plugins that validate arguments and return ERROR strings on bad input."""

from __future__ import annotations

from abc import abstractmethod
from collections.abc import Mapping
from typing import Any


class ToolPlugin:
    """Turns ``ValueError`` (bad/missing arguments) into ``"ERROR: ..."`` results.

    Concrete plugins define ``metadata``/``parameters`` and implement
    :meth:`_run`; unexpected exceptions propagate for the registry to isolate.
    """

    async def execute(self, arguments: Mapping[str, Any]) -> str:
        try:
            return await self._run(arguments)
        except ValueError as exc:
            return f"ERROR: {exc}"

    @abstractmethod
    async def _run(self, arguments: Mapping[str, Any]) -> str: ...


def require_str(arguments: Mapping[str, Any], key: str) -> str:
    value = arguments.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"missing or empty '{key}'")
    return value.strip()


def require_int(arguments: Mapping[str, Any], key: str) -> int:
    try:
        return int(arguments[key])
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError(f"'{key}' must be an integer") from exc
