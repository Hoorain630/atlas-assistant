"""PDF text extraction against a real generated PDF."""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("pypdf")  # PDF text extraction backend (vision extra)

from assistant.automation.errors import AutomationError  # noqa: E402
from assistant.vision.pdf import extract_pdf_text  # noqa: E402


def _make_pdf(text: str) -> bytes:
    """Build a minimal valid single-page PDF containing *text*."""
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
    ]
    stream = f"BT /F1 24 Tf 72 720 Td ({text}) Tj ET".encode()
    objects.append(
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream"
    )
    objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")

    out = bytearray(b"%PDF-1.4\n")
    offsets: list[int] = []
    for index, obj in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{index} 0 obj\n".encode() + obj + b"\nendobj\n"
    xref_pos = len(out)
    out += b"xref\n" + f"0 {len(objects) + 1}\n".encode() + b"0000000000 65535 f \n"
    for offset in offsets:
        out += f"{offset:010d} 00000 n \n".encode()
    out += (
        b"trailer\n"
        + f"<< /Size {len(objects) + 1} /Root 1 0 R >>".encode()
        + b"\nstartxref\n"
        + str(xref_pos).encode()
        + b"\n%%EOF"
    )
    return bytes(out)


def test_extracts_text_from_a_real_pdf(tmp_path: Path) -> None:
    pdf = tmp_path / "doc.pdf"
    pdf.write_bytes(_make_pdf("Hello Atlas PDF"))

    result = extract_pdf_text(str(pdf))

    assert "Hello Atlas PDF" in result.text
    assert result.total_pages == 1
    assert result.truncated is False


def test_missing_pdf_is_not_found() -> None:
    with pytest.raises(AutomationError) as exc:
        extract_pdf_text("Z:/nope.pdf")
    assert exc.value.kind == "not_found"


def test_non_pdf_extension_is_rejected(tmp_path: Path) -> None:
    other = tmp_path / "note.txt"
    other.write_text("x")
    with pytest.raises(AutomationError) as exc:
        extract_pdf_text(str(other))
    assert exc.value.kind == "invalid_input"
