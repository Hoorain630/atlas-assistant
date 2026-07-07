"""The confirmation contract for risky actions.

Actions with ``risk="confirm"`` or ``"dangerous"`` pause until an explicit
approval arrives through a :class:`ConfirmationProvider` (the chat REPL
provides a CLI y/n one; the GUI will provide a dialog). The dispatcher
fails closed: no provider, a timeout, or a provider error all mean **deny**.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, runtime_checkable

from assistant.plugins.api import Risk


@dataclass(frozen=True, kw_only=True)
class ConfirmationRequest:
    """Everything a human needs to decide on one action."""

    action: str
    risk: Risk
    call_id: str
    params_preview: str


@runtime_checkable
class ConfirmationProvider(Protocol):
    """A channel that can ask the user to approve one action."""

    async def confirm(self, request: ConfirmationRequest) -> bool:
        """True to approve. Any exception or hang is treated as denial."""
        ...
