"""Shared base and argument helpers for the automation plugins.

Underscore-prefixed so the loader does not treat it as a discoverable
plugin. Each automation plugin subclasses :class:`AutomationPlugin`,
delegates OS work to the shared executor, and raises
:class:`AutomationError` (including for bad arguments) which the base turns
into a clean ``"ERROR: ..."`` result the model can react to.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from assistant.automation.errors import AutomationError
from assistant.automation.executor import CommandRunner


class AutomationPlugin:
    """Common plumbing: hold the executor, funnel errors into results."""

    def __init__(self, runner: CommandRunner) -> None:
        self._runner = runner

    async def execute(self, arguments: Mapping[str, Any]) -> str:
        try:
            return await self._dispatch(arguments)
        except AutomationError as exc:
            return f"ERROR: {exc}"

    async def _dispatch(self, arguments: Mapping[str, Any]) -> str:  # pragma: no cover - abstract
        raise NotImplementedError


def require_str(arguments: Mapping[str, Any], key: str) -> str:
    value = arguments.get(key)
    if not isinstance(value, str) or not value.strip():
        raise AutomationError(
            f"'{key}' is required and must be a non-empty string", kind="invalid_input"
        )
    return value.strip()


def require_int(arguments: Mapping[str, Any], key: str) -> int:
    value = arguments.get(key)
    try:
        return int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        raise AutomationError(
            f"'{key}' is required and must be an integer", kind="invalid_input"
        ) from None


def optional_int(arguments: Mapping[str, Any], key: str) -> int | None:
    if arguments.get(key) is None:
        return None
    return require_int(arguments, key)
