"""Shared async HTTP helpers for the web capabilities."""

from __future__ import annotations

from typing import Any

from assistant.web.errors import WebError

_USER_AGENT = "Atlas/1.0 (+https://github.com/atlas-assistant) personal-assistant"
_TIMEOUT = 20.0


def _client() -> Any:
    try:
        import httpx
    except ImportError as exc:  # pragma: no cover - httpx ships with the web extra
        raise WebError("httpx is not installed (the 'web' extra)", kind="backend_missing") from exc
    return httpx


async def get_json(
    url: str, *, params: dict[str, Any] | None = None, timeout: float = _TIMEOUT
) -> Any:
    """GET *url* and parse JSON, mapping failures to :class:`WebError`."""
    httpx = _client()
    try:
        async with httpx.AsyncClient(
            timeout=timeout, headers={"User-Agent": _USER_AGENT}, follow_redirects=True
        ) as client:
            response = await client.get(url, params=params)
    except httpx.TimeoutException as exc:
        raise WebError(f"request to {url} timed out", kind="network") from exc
    except httpx.HTTPError as exc:
        raise WebError(f"request to {url} failed: {exc}", kind="network") from exc
    if response.status_code == 429:
        raise WebError(f"{url} rate-limited us (HTTP 429)", kind="rate_limited")
    if response.status_code == 404:
        raise WebError(f"{url} returned 404", kind="not_found")
    if response.status_code >= 400:
        raise WebError(f"{url} returned HTTP {response.status_code}", kind="backend_error")
    try:
        return response.json()
    except ValueError as exc:
        raise WebError(f"{url} did not return JSON", kind="backend_error") from exc


async def get_text(url: str, *, timeout: float = _TIMEOUT) -> str:
    """GET *url* and return the response body text."""
    httpx = _client()
    try:
        async with httpx.AsyncClient(
            timeout=timeout, headers={"User-Agent": _USER_AGENT}, follow_redirects=True
        ) as client:
            response = await client.get(url)
    except httpx.TimeoutException as exc:
        raise WebError(f"request to {url} timed out", kind="network") from exc
    except httpx.HTTPError as exc:
        raise WebError(f"request to {url} failed: {exc}", kind="network") from exc
    if response.status_code >= 400:
        raise WebError(f"{url} returned HTTP {response.status_code}", kind="backend_error")
    return str(response.text)
