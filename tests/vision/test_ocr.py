"""OCR engine tests: result parsing across API versions, engine wrapper."""

from __future__ import annotations

import pytest

from assistant.automation.errors import AutomationError
from assistant.vision.ocr import (
    OcrResult,
    RapidOcrEngine,
    _lines_from_result,
    create_ocr_engine,
)


class _NewApiResult:
    """Mimics RapidOCR 2.x output (a .txts tuple)."""

    def __init__(self, txts: tuple[str, ...]) -> None:
        self.txts = txts


def test_parses_new_api_txts() -> None:
    assert _lines_from_result(_NewApiResult(("hello", "world"))) == ["hello", "world"]


def test_parses_new_api_drops_empty() -> None:
    assert _lines_from_result(_NewApiResult(("a", "", "b"))) == ["a", "b"]


def test_parses_old_tuple_api() -> None:
    old = ([[[0, 0], "line one", 0.99], [[0, 10], "line two", 0.98]], 0.5)
    assert _lines_from_result(old) == ["line one", "line two"]


def test_parses_old_list_api() -> None:
    rows = [[[0, 0], "only", 0.9]]
    assert _lines_from_result(rows) == ["only"]


def test_none_and_empty_results() -> None:
    assert _lines_from_result(None) == []
    assert _lines_from_result(_NewApiResult(())) == []
    assert _lines_from_result((None, 0.0)) == []


def test_create_ocr_engine_rejects_unknown_backend() -> None:
    with pytest.raises(AutomationError):
        create_ocr_engine("tesseract")


async def test_engine_extract_uses_backend(monkeypatch: pytest.MonkeyPatch) -> None:
    engine = RapidOcrEngine()
    monkeypatch.setattr(engine, "_load", lambda: (lambda frame: _NewApiResult(("mocked text",))))
    monkeypatch.setattr("assistant.vision.ocr._decode", lambda image: "frame")

    result = await engine.extract(b"fake-png-bytes")

    assert isinstance(result, OcrResult)
    assert result.text == "mocked text"
    assert result.line_count == 1


async def test_engine_rejects_empty_image() -> None:
    with pytest.raises(AutomationError) as exc:
        await RapidOcrEngine().extract(b"")
    assert exc.value.kind == "invalid_input"
