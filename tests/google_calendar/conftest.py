"""A minimal fake httpx for Google Calendar auth/client tests (no real network)."""

from __future__ import annotations

import json as _json
from collections.abc import AsyncIterator, Callable
from pathlib import Path
from typing import Any

import pytest

from assistant.database.engine import Database


@pytest.fixture
async def db(tmp_path: Path) -> AsyncIterator[Database]:
    database = Database(tmp_path / "gcal.db")
    await database.open()
    yield database
    await database.close()


class FakeResponse:
    def __init__(self, status_code: int = 200, payload: Any = None, text: str = "") -> None:
        self.status_code = status_code
        self._payload = payload
        self.text = text or (_json.dumps(payload) if payload is not None else "")
        self.content = self.text.encode()

    def json(self) -> Any:
        if self._payload is None:
            raise ValueError("no json body")
        return self._payload


class _FakeClient:
    def __init__(self, handler: Callable[..., FakeResponse]) -> None:
        self._handler = handler

    async def __aenter__(self) -> _FakeClient:
        return self

    async def __aexit__(self, *_exc: object) -> bool:
        return False

    async def post(self, url: str, data: Any = None, headers: Any = None) -> FakeResponse:
        return self._handler("POST", url, {"data": data})

    async def request(
        self, method: str, url: str, params: Any = None, json: Any = None, headers: Any = None
    ) -> FakeResponse:
        return self._handler(method, url, {"params": params, "json": json})


class FakeHttpx:
    HTTPError = Exception

    class TimeoutException(Exception):
        pass

    def __init__(self, handler: Callable[..., FakeResponse]) -> None:
        self._handler = handler

    def AsyncClient(self, **_kwargs: Any) -> _FakeClient:  # noqa: N802 - mimics httpx
        return _FakeClient(self._handler)


def install_httpx(
    monkeypatch: pytest.MonkeyPatch, module: Any, handler: Callable[..., FakeResponse]
) -> None:
    monkeypatch.setattr(module, "_httpx", lambda: FakeHttpx(handler))
