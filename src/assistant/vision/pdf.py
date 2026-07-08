"""Basic PDF text extraction (pypdf).

Extracts the embedded text layer. Scanned/image-only PDFs have no text
layer and yield nothing - OCR-of-PDF-pages is out of scope here (it belongs
with the later document-understanding work), and this reports that clearly
rather than pretending to fail.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from assistant.automation.errors import AutomationError


@dataclass(frozen=True)
class PdfText:
    text: str
    pages_read: int
    total_pages: int
    truncated: bool


def extract_pdf_text(path: str, *, max_pages: int = 50) -> PdfText:
    """Return the embedded text of the first *max_pages* pages of a PDF."""
    pdf_path = Path(path).expanduser()
    if not pdf_path.exists():
        raise AutomationError(f"PDF not found: {path}", kind="not_found")
    if pdf_path.suffix.lower() != ".pdf":
        raise AutomationError(f"not a PDF file: {path}", kind="invalid_input")

    try:
        from pypdf import PdfReader
        from pypdf.errors import PdfReadError
    except ImportError as exc:
        raise AutomationError(
            "the 'pypdf' backend is not installed (pip install pypdf)",
            kind="backend_missing",
        ) from exc

    try:
        reader = PdfReader(str(pdf_path))
        if reader.is_encrypted:
            # Try an empty password (common for "owner-locked but readable").
            try:
                reader.decrypt("")
            except Exception as exc:
                raise AutomationError(
                    "the PDF is password-protected", kind="permission_denied"
                ) from exc
        total = len(reader.pages)
        chunks: list[str] = []
        for page in reader.pages[:max_pages]:
            chunks.append(page.extract_text() or "")
    except AutomationError:
        raise
    except PdfReadError as exc:
        raise AutomationError(f"could not read the PDF: {exc}", kind="invalid_input") from exc
    except Exception as exc:
        raise AutomationError(f"could not read the PDF: {exc}") from exc

    text = "\n".join(chunk for chunk in chunks if chunk.strip())
    return PdfText(
        text=text,
        pages_read=min(total, max_pages),
        total_pages=total,
        truncated=total > max_pages,
    )
