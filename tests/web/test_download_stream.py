"""download_file streaming: success, size cap, HTTP + scheme errors."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import httpx
import pytest

import assistant.web.download as download
from assistant.web.errors import WebError


def _install(
    monkeypatch: pytest.MonkeyPatch, handler: Callable[[httpx.Request], httpx.Response]
) -> None:
    class Shim:
        HTTPError = httpx.HTTPError

        def AsyncClient(self, **kwargs: object) -> httpx.AsyncClient:  # noqa: N802
            kwargs.pop("transport", None)
            return httpx.AsyncClient(transport=httpx.MockTransport(handler), **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(download, "_httpx", lambda: Shim())


async def test_download_writes_file(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    _install(monkeypatch, lambda req: httpx.Response(200, content=b"hello world"))
    dest = tmp_path / "sub" / "file.bin"
    result = await download.download_file("https://x.example/f", dest)
    assert dest.read_bytes() == b"hello world"
    assert result.bytes_written == 11


async def test_download_size_cap_removes_partial(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _install(monkeypatch, lambda req: httpx.Response(200, content=b"x" * 100))
    dest = tmp_path / "big.bin"
    with pytest.raises(WebError) as exc:
        await download.download_file("https://x.example/f", dest, max_bytes=10)
    assert exc.value.kind == "invalid_input"
    assert not dest.exists()  # partial file cleaned up


async def test_download_http_error(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    _install(monkeypatch, lambda req: httpx.Response(404))
    with pytest.raises(WebError) as exc:
        await download.download_file("https://x.example/missing", tmp_path / "f")
    assert exc.value.kind == "network"


async def test_download_rejects_non_http(tmp_path: Path) -> None:
    with pytest.raises(WebError) as exc:
        await download.download_file("ftp://x.example/f", tmp_path / "f")
    assert exc.value.kind == "invalid_input"
