"""LLM-layer errors.

Adapters translate every vendor SDK exception into :class:`ProviderError`
so callers never import (or catch) vendor exception types.
"""

from __future__ import annotations

from assistant.core.errors import AssistantError


class ProviderError(AssistantError):
    """An LLM request failed.

    Attributes:
        provider: Configured provider name the request was sent to.
        retryable: Whether retrying (or failing over) is reasonable -
            true for rate limits, timeouts, connection errors, and 5xx.
        status_code: HTTP status, when the failure was an HTTP response.
    """

    def __init__(
        self,
        message: str,
        *,
        provider: str,
        retryable: bool = False,
        status_code: int | None = None,
    ) -> None:
        super().__init__(message)
        self.provider = provider
        self.retryable = retryable
        self.status_code = status_code
