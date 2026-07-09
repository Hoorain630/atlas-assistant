"""Shared web HTTP helpers: status/exception mapping to WebError."""

from __future__ import annotations

from collections.abc import Callable

import httpx
import pytest

import assistant.web.http as http
from assistant.web.errors import WebError


def _install(
    monkeypatch: pytest.MonkeyPatch, handler: Callable[[httpx.Request], httpx.Response]
) -> None:
    class Shim:
        TimeoutException = httpx.TimeoutException
        HTTPError = httpx.HTTPError

        def AsyncClient(self, **kwargs: object) -> httpx.AsyncClient:  # noqa: N802
            kwargs.pop("transport", None)
            return httpx.AsyncClient(transport=httpx.MockTransport(handler), **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(http, "_client", lambda: Shim())


async def test_get_json_ok(monkeypatch: pytest.MonkeyPatch) -> None:
    _install(monkeypatch, lambda req: httpx.Response(200, json={"ok": True}))
    assert await http.get_json("https://x.example") == {"ok": True}


async def test_get_json_passes_params(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict[str, str] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        return httpx.Response(200, json={})

    _install(monkeypatch, handler)
    await http.get_json("https://x.example", params={"q": "hi", "n": "2"})
    assert "q=hi" in seen["url"] and "n=2" in seen["url"]


@pytest.mark.parametrize(
    ("status", "kind"),
    [(429, "rate_limited"), (404, "not_found"), (500, "backend_error"), (403, "backend_error")],
)
async def test_get_json_status_errors(
    monkeypatch: pytest.MonkeyPatch, status: int, kind: str
) -> None:
    _install(monkeypatch, lambda req: httpx.Response(status))
    with pytest.raises(WebError) as exc:
        await http.get_json("https://x.example")
    assert exc.value.kind == kind


async def test_get_json_non_json_body(monkeypatch: pytest.MonkeyPatch) -> None:
    _install(monkeypatch, lambda req: httpx.Response(200, text="not json"))
    with pytest.raises(WebError) as exc:
        await http.get_json("https://x.example")
    assert exc.value.kind == "backend_error"


async def test_get_json_timeout(monkeypatch: pytest.MonkeyPatch) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.TimeoutException("slow")

    _install(monkeypatch, handler)
    with pytest.raises(WebError) as exc:
        await http.get_json("https://x.example")
    assert exc.value.kind == "network"


async def test_get_json_connect_error(monkeypatch: pytest.MonkeyPatch) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("no route")

    _install(monkeypatch, handler)
    with pytest.raises(WebError) as exc:
        await http.get_json("https://x.example")
    assert exc.value.kind == "network"


async def test_get_text_ok_and_error(monkeypatch: pytest.MonkeyPatch) -> None:
    _install(monkeypatch, lambda req: httpx.Response(200, text="hello body"))
    assert await http.get_text("https://x.example") == "hello body"

    _install(monkeypatch, lambda req: httpx.Response(503))
    with pytest.raises(WebError) as exc:
        await http.get_text("https://x.example")
    assert exc.value.kind == "backend_error"
