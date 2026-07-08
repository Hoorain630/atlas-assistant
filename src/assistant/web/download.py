"""Streamed file downloads with a downloads-folder containment check."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from assistant.web.errors import WebError


def within_directory(path: Path, base: Path) -> bool:
    """Whether *path* resolves to somewhere inside *base*. Pure/testable."""
    try:
        path.expanduser().resolve().relative_to(base.expanduser().resolve())
        return True
    except ValueError:
        return False


@dataclass(frozen=True)
class DownloadResult:
    path: Path
    bytes_written: int


async def download_file(
    url: str, destination: Path, *, max_bytes: int = 500 * 1024 * 1024
) -> DownloadResult:
    """Stream *url* to *destination* (creating parents); cap at *max_bytes*."""
    if not url.lower().startswith(("http://", "https://")):
        raise WebError("only http(s) URLs can be downloaded", kind="invalid_input")
    httpx = _httpx()
    destination = destination.expanduser()
    destination.parent.mkdir(parents=True, exist_ok=True)
    written = 0
    try:
        async with (
            httpx.AsyncClient(timeout=60.0, follow_redirects=True) as client,
            client.stream("GET", url) as response,
        ):
            if response.status_code >= 400:
                raise WebError(f"download failed: HTTP {response.status_code}", kind="network")
            with destination.open("wb") as handle:
                async for chunk in response.aiter_bytes():
                    written += len(chunk)
                    if written > max_bytes:
                        handle.close()
                        destination.unlink(missing_ok=True)
                        raise WebError("download exceeded the size limit", kind="invalid_input")
                    handle.write(chunk)
    except WebError:
        raise
    except httpx.HTTPError as exc:
        raise WebError(f"download failed: {exc}", kind="network") from exc
    return DownloadResult(path=destination, bytes_written=written)


def _httpx() -> Any:
    try:
        import httpx
    except ImportError as exc:  # pragma: no cover
        raise WebError("downloads need httpx (the 'web' extra)", kind="backend_missing") from exc
    return httpx
