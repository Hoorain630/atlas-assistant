"""Automation error taxonomy.

Every OS-call failure is wrapped in :class:`AutomationError` with a
machine-usable ``kind`` so plugins never let a raw ``pywintypes.error`` or
``FileNotFoundError`` bubble up to the model.
"""

from __future__ import annotations

from typing import Literal

from assistant.core.errors import AssistantError

AutomationErrorKind = Literal[
    "not_found",         # target app / window / element does not exist
    "permission_denied", # the OS refused (foreground lock, UAC, elevation)
    "backend_missing",   # the required library is not installed
    "unsupported",       # not supported on this platform / configuration
    "invalid_input",     # caller-supplied arguments are wrong
    "backend_error",     # the backend failed for another reason
]


class AutomationError(AssistantError):
    """A system-automation action failed, with a categorized reason."""

    def __init__(self, message: str, *, kind: AutomationErrorKind = "backend_error") -> None:
        super().__init__(message)
        self.kind = kind

    def __str__(self) -> str:
        return f"{super().__str__()} ({self.kind})"
