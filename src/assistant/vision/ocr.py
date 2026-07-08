"""Local OCR behind a swappable engine interface.

Default backend: **RapidOCR** (ONNX Runtime). Chosen over PaddleOCR and
EasyOCR because it runs PaddleOCR's PP-OCR detection/recognition models
through ONNX Runtime with no PaddlePaddle or PyTorch dependency - the exact
install friction those two hit on Windows/Python 3.13 - while staying
actively maintained (PP-OCRv5/v6, 3.13 wheels) and offline. ONNX Runtime is
already in the tree via ChromaDB. Table-structure extraction is out of
scope (that's the chart/layout follow-up), so RapidOCR's lack of
PP-Structure is not a loss here.

The engine is an :class:`OcrEngine` protocol so the backend can be swapped
without touching callers, mirroring the embeddings abstraction.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Any, Protocol, runtime_checkable

from assistant.automation.errors import AutomationError


@dataclass(frozen=True)
class OcrResult:
    """Text recovered from an image."""

    text: str
    line_count: int


@runtime_checkable
class OcrEngine(Protocol):
    """Extracts text from an image (PNG/JPEG bytes)."""

    name: str

    async def extract(self, image: bytes) -> OcrResult: ...


class RapidOcrEngine:
    """RapidOCR (ONNX Runtime) OCR engine; model loads once, lazily."""

    name = "rapidocr"

    def __init__(self) -> None:
        self._engine: Any = None

    async def extract(self, image: bytes) -> OcrResult:
        if not image:
            raise AutomationError("no image data to OCR", kind="invalid_input")
        return await asyncio.to_thread(self._extract_sync, image)

    def _extract_sync(self, image: bytes) -> OcrResult:
        engine = self._load()
        frame = _decode(image)
        try:
            raw = engine(frame)
        except Exception as exc:
            raise AutomationError(f"OCR failed: {exc}") from exc
        lines = _lines_from_result(raw)
        return OcrResult(text="\n".join(lines), line_count=len(lines))

    def _load(self) -> Any:
        if self._engine is None:
            try:
                from rapidocr import RapidOCR
            except ImportError as exc:
                raise AutomationError(
                    "the 'rapidocr' backend is not installed "
                    "(pip install rapidocr onnxruntime)",
                    kind="backend_missing",
                ) from exc
            self._engine = RapidOCR()
        return self._engine


def _decode(image: bytes) -> Any:
    """Decode PNG/JPEG bytes to a BGR ndarray for the OCR engine."""
    try:
        import cv2
        import numpy as np
    except ImportError as exc:
        raise AutomationError(
            "image decoding needs opencv (pip install opencv-python)",
            kind="backend_missing",
        ) from exc
    array = np.frombuffer(image, dtype=np.uint8)
    frame = cv2.imdecode(array, cv2.IMREAD_COLOR)
    if frame is None:
        raise AutomationError("could not decode the image bytes", kind="invalid_input")
    return frame


def _lines_from_result(raw: Any) -> list[str]:
    """Pull text lines out of a RapidOCR result, tolerating API versions.

    RapidOCR 2.x returns an object with a ``txts`` tuple; the older
    ``rapidocr_onnxruntime`` returned ``(list_of_[box, text, score], elapse)``
    or ``None``. Both are handled so a backend swap or pin change doesn't
    break extraction.
    """
    if raw is None:
        return []
    txts = getattr(raw, "txts", None)
    if txts is not None:
        return [str(t) for t in txts if t]
    rows = raw[0] if isinstance(raw, tuple) else raw
    if not rows:
        return []
    lines: list[str] = []
    for row in rows:
        if isinstance(row, (list, tuple)) and len(row) >= 2 and row[1]:
            lines.append(str(row[1]))
    return lines


def create_ocr_engine(backend: str = "rapidocr") -> OcrEngine:
    """Build the configured OCR engine (only ``rapidocr`` today)."""
    if backend == "rapidocr":
        return RapidOcrEngine()
    raise AutomationError(f"unknown OCR backend '{backend}'", kind="invalid_input")
