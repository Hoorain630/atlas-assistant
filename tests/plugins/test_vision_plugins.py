"""Vision and PDF plugin tests: OS/OCR/model calls all mocked."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

import pytest
from conftest import InlineRunner

from assistant.automation import system_ops
from assistant.automation.errors import AutomationError
from assistant.llm.errors import ProviderError
from assistant.llm.types import ChatMessage, ChatResult, ToolSpec, Usage
from assistant.plugins.builtin import pdf as pdf_module
from assistant.plugins.builtin.pdf import PdfPlugin
from assistant.plugins.builtin.vision import VisionPlugin
from assistant.vision.ocr import OcrResult


class FakeOcr:
    name = "fake"

    def __init__(self, text: str = "line 1\nline 2") -> None:
        self.text = text
        self.calls: list[bytes] = []

    async def extract(self, image: bytes) -> OcrResult:
        self.calls.append(image)
        return OcrResult(text=self.text, line_count=self.text.count("\n") + 1)


class FakeRouter:
    def __init__(self, reply: str = "a description", error: ProviderError | None = None) -> None:
        self.reply = reply
        self.error = error
        self.messages: list[ChatMessage] = []

    async def generate(
        self,
        messages: Sequence[ChatMessage],
        *,
        provider: str | None = None,
        tools: Sequence[ToolSpec] = (),
        max_tokens: int | None = None,
    ) -> ChatResult:
        if self.error is not None:
            raise self.error
        self.messages = list(messages)
        return ChatResult(
            message=ChatMessage.assistant(self.reply),
            model="fake",
            provider="fake",
            finish_reason="stop",
            usage=Usage(),
        )


def _vision(runner: InlineRunner, *, ocr: FakeOcr, router: FakeRouter) -> VisionPlugin:
    return VisionPlugin(runner, ocr_engine=ocr, router=router, provider="gemini")


# -- describe -----------------------------------------------------------------


async def test_describe_captures_ocrs_and_calls_model(
    monkeypatch: pytest.MonkeyPatch, runner: InlineRunner
) -> None:
    monkeypatch.setattr(system_ops, "capture_screenshot_bytes", lambda region=None: b"SCREEN")
    ocr, router = FakeOcr(), FakeRouter("It's a terminal.")
    result = await _vision(runner, ocr=ocr, router=router).execute(
        {"action": "describe", "instruction": "what's here?"}
    )

    assert result == "It's a terminal."
    assert ocr.calls == [b"SCREEN"]  # captured screen was OCR'd
    assert router.messages[-1].images[0].data == b"SCREEN"  # image sent to model
    assert "line 1" in router.messages[-1].content  # OCR text forwarded


async def test_describe_region(
    monkeypatch: pytest.MonkeyPatch, runner: InlineRunner
) -> None:
    captured_region: list = []
    monkeypatch.setattr(
        system_ops,
        "capture_screenshot_bytes",
        lambda region=None: captured_region.append(region) or b"REGION",
    )
    await _vision(runner, ocr=FakeOcr(), router=FakeRouter()).execute(
        {"action": "describe", "left": 0, "top": 0, "width": 400, "height": 300}
    )
    assert captured_region == [(0, 0, 400, 300)]


async def test_describe_partial_region_is_error(runner: InlineRunner) -> None:
    result = await _vision(runner, ocr=FakeOcr(), router=FakeRouter()).execute(
        {"action": "describe", "left": 0, "top": 0}
    )
    assert result.startswith("ERROR:") and "region needs all" in result


async def test_describe_model_error_is_clean(
    monkeypatch: pytest.MonkeyPatch, runner: InlineRunner
) -> None:
    monkeypatch.setattr(system_ops, "capture_screenshot_bytes", lambda region=None: b"S")
    router = FakeRouter(error=ProviderError("no vision model", provider="ollama"))
    result = await _vision(runner, ocr=FakeOcr(), router=router).execute({"action": "describe"})
    assert result.startswith("ERROR:") and "vision model" in result


# -- ocr ----------------------------------------------------------------------


async def test_ocr_screen(monkeypatch: pytest.MonkeyPatch, runner: InlineRunner) -> None:
    monkeypatch.setattr(system_ops, "capture_screenshot_bytes", lambda region=None: b"SCREEN")
    result = await _vision(runner, ocr=FakeOcr("hello"), router=FakeRouter()).execute(
        {"action": "ocr"}
    )
    assert "hello" in result


async def test_ocr_image_file(
    monkeypatch: pytest.MonkeyPatch, runner: InlineRunner, tmp_path: Path
) -> None:
    img = tmp_path / "shot.png"
    img.write_bytes(b"IMGDATA")
    ocr = FakeOcr("text in file")
    result = await _vision(runner, ocr=ocr, router=FakeRouter()).execute(
        {"action": "ocr", "path": str(img)}
    )
    assert ocr.calls == [b"IMGDATA"]  # read the file, not the screen
    assert "text in file" in result


async def test_ocr_missing_image_is_error(runner: InlineRunner) -> None:
    result = await _vision(runner, ocr=FakeOcr(), router=FakeRouter()).execute(
        {"action": "ocr", "path": "Z:/nope.png"}
    )
    assert result.startswith("ERROR:") and "not_found" in result


async def test_ocr_no_text(monkeypatch: pytest.MonkeyPatch, runner: InlineRunner) -> None:
    monkeypatch.setattr(system_ops, "capture_screenshot_bytes", lambda region=None: b"S")
    result = await _vision(runner, ocr=FakeOcr(""), router=FakeRouter()).execute({"action": "ocr"})
    assert result == "No text detected."


# -- pdf ----------------------------------------------------------------------


async def test_pdf_extracts_text(monkeypatch: pytest.MonkeyPatch) -> None:
    from assistant.vision.pdf import PdfText

    monkeypatch.setattr(
        pdf_module,
        "extract_pdf_text",
        lambda path, max_pages: PdfText(
            text="doc body", pages_read=1, total_pages=1, truncated=False
        ),
    )
    result = await PdfPlugin(max_pages=50).execute({"path": "x.pdf"})
    assert "doc body" in result


async def test_pdf_reports_scanned(monkeypatch: pytest.MonkeyPatch) -> None:
    from assistant.vision.pdf import PdfText

    monkeypatch.setattr(
        pdf_module,
        "extract_pdf_text",
        lambda path, max_pages: PdfText(text="", pages_read=3, total_pages=3, truncated=False),
    )
    result = await PdfPlugin(max_pages=50).execute({"path": "scan.pdf"})
    assert "scanned/image-only" in result


async def test_pdf_error_maps_to_error_string(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(path: str, max_pages: int) -> object:
        raise AutomationError("PDF not found: x.pdf", kind="not_found")

    monkeypatch.setattr(pdf_module, "extract_pdf_text", boom)
    result = await PdfPlugin(max_pages=50).execute({"path": "x.pdf"})
    assert result.startswith("ERROR:") and "not_found" in result


async def test_pdf_missing_path_is_error() -> None:
    result = await PdfPlugin(max_pages=50).execute({})
    assert result.startswith("ERROR:") and "path" in result
