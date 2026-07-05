"""Browser automation provider interface.

First adapter (later phase): **Playwright**. The protocol stays deliberately
small until the browser plugin's needs are proven; it will grow methods for
form filling and multi-step flows behind the same interface.

Security note: page content returned by any method is UNTRUSTED provenance
(see :class:`atlas.execution.context.TrustLevel`) — placing it into an AI
context marks downstream actions for policy escalation.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict, Field

__all__ = ["BrowserProvider", "PageContent"]


class PageContent(BaseModel):
    """Extracted, untrusted content of a web page."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    url: str
    title: str = ""
    text: str = Field(default="", description="Readable text extraction (not raw HTML).")


@runtime_checkable
class BrowserProvider(Protocol):
    """Contract every browser automation adapter implements.

    TODO(later phase): extend with element interaction (click/fill/select)
    once the browser plugin defines its capability set.
    """

    async def navigate(self, url: str) -> None:
        """Open ``url`` in the managed browser context."""
        ...

    async def extract(self) -> PageContent:
        """Return the current page's readable content (untrusted)."""
        ...
