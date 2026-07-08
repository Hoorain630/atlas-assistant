"""PDF text extraction plugin."""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from typing import Any

from assistant.plugins.api import Plugin, PluginMetadata, PluginServices
from assistant.plugins.builtin._automation_base import AutomationPlugin, require_str
from assistant.vision.pdf import extract_pdf_text

_OUTPUT_MAX = 6000


class PdfPlugin(AutomationPlugin):
    """Extract the embedded text of a PDF file."""

    metadata = PluginMetadata(
        name="pdf",
        description=(
            "Extract the text from a PDF file by 'path'. Returns the "
            "embedded text layer. Scanned/image-only PDFs have no text "
            "layer and return nothing - say so if that happens."
        ),
        permissions=("system.files",),
        risk="safe",
    )

    parameters: Mapping[str, Any] = {
        "type": "object",
        "properties": {
            "path": {"type": "string", "description": "Path to the .pdf file."},
        },
        "required": ["path"],
        "additionalProperties": False,
    }

    def __init__(self, max_pages: int) -> None:
        # PDF work is plain CPU/IO - run it off the loop, not on the STA thread.
        self._max_pages = max_pages

    async def _dispatch(self, arguments: Mapping[str, Any]) -> str:
        path = require_str(arguments, "path")
        result = await asyncio.to_thread(
            extract_pdf_text, path, max_pages=self._max_pages
        )
        if not result.text.strip():
            return (
                f"No extractable text in {path} "
                f"({result.total_pages} page(s)) - it may be scanned/image-only."
            )
        body = result.text
        if len(body) > _OUTPUT_MAX:
            body = body[:_OUTPUT_MAX] + "\n... (truncated)"
        note = (
            f" (first {result.pages_read} of {result.total_pages} pages)"
            if result.truncated
            else ""
        )
        return f"Text from {path}{note}:\n{body}"


def create_plugin(services: PluginServices) -> Plugin:
    return PdfPlugin(max_pages=services.settings.vision.max_pdf_pages)
