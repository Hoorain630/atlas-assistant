"""Permission policy: glob allow/block lists, block always wins.

Plugins declare required permissions (capability tags like ``"database"``
or ``"network"``); the active profile's config decides which are usable.
A plugin runs only if **every** declared permission matches the allow-list
and **none** matches the block-list.
"""

from __future__ import annotations

import fnmatch
from collections.abc import Sequence
from dataclasses import dataclass


@dataclass(frozen=True, kw_only=True)
class PermissionDecision:
    """The outcome of a policy check, with a human/audit-readable reason."""

    allowed: bool
    reason: str


class PermissionPolicy:
    """Evaluates declared permissions against configured allow/block lists.

    Patterns are shell-style globs (``fnmatch``): ``"*"`` matches
    everything, ``"system*"`` matches ``system.shell`` etc. The default
    policy (allow ``"*"``, block nothing) permits everything - lockdown is
    a config edit, never a code change.
    """

    def __init__(
        self,
        *,
        allow: Sequence[str] = ("*",),
        block: Sequence[str] = (),
    ) -> None:
        self._allow = tuple(allow)
        self._block = tuple(block)

    def check(self, permissions: Sequence[str]) -> PermissionDecision:
        """Decide whether an action with *permissions* may run. Block wins."""
        for permission in permissions:
            for pattern in self._block:
                if fnmatch.fnmatchcase(permission, pattern):
                    return PermissionDecision(
                        allowed=False,
                        reason=f"permission '{permission}' is blocked by pattern '{pattern}'",
                    )
        for permission in permissions:
            if not any(fnmatch.fnmatchcase(permission, pattern) for pattern in self._allow):
                return PermissionDecision(
                    allowed=False,
                    reason=f"permission '{permission}' is not covered by the allow-list",
                )
        return PermissionDecision(allowed=True, reason="all declared permissions permitted")
