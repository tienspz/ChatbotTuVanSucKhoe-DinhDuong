from pathlib import Path

import pytest
from pypdf import PdfWriter

from app.services.pdf_rag.errors import PdfNoTextLayerError, PdfNotFoundError
from app.services.pdf_rag.extractor import extract_pdf


def _write_minimal_pdf(path: Path, text: str) -> None:
    escaped_text = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    content = f"BT /F1 12 Tf 72 720 Td ({escaped_text}) Tj ET".encode("latin-1")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        (
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            b"/Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>"
        ),
        b"<< /Length "
        + str(len(content)).encode("ascii")
        + b" >>\nstream\n"
        + content
        + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]

    pdf = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = [0]
    for number, value in enumerate(objects, start=1):
        offsets.append(len(pdf))
        pdf.extend(f"{number} 0 obj\n".encode("ascii"))
        pdf.extend(value)
        pdf.extend(b"\nendobj\n")

    xref_offset = len(pdf)
    pdf.extend(f"xref\n0 {len(objects) + 1}\n".encode("ascii"))
    pdf.extend(b"0000000000 65535 f \n")
    for offset in offsets[1:]:
        pdf.extend(f"{offset:010d} 00000 n \n".encode("ascii"))
    pdf.extend(
        (
            f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
            f"startxref\n{xref_offset}\n%%EOF\n"
        ).encode("ascii")
    )
    path.write_bytes(pdf)


def test_extract_pdf_reads_each_page_with_page_numbers(tmp_path: Path) -> None:
    pdf_path = tmp_path / "huong-dan.pdf"
    _write_minimal_pdf(pdf_path, "A healthy diet includes vegetables and fruit.")

    document = extract_pdf(pdf_path, source_path="corpus/huong-dan.pdf")

    assert document.page_count == 1
    assert document.source_path == "corpus/huong-dan.pdf"
    assert document.pages[0].page_number == 1
    assert "healthy diet" in document.pages[0].text
    assert len(document.sha256) == 64
    assert document.document_id.startswith("pdf-")


def test_extract_pdf_rejects_pdf_without_text_layer(tmp_path: Path) -> None:
    pdf_path = tmp_path / "scan.pdf"
    writer = PdfWriter()
    writer.add_blank_page(width=612, height=792)
    with pdf_path.open("wb") as output:
        writer.write(output)

    with pytest.raises(PdfNoTextLayerError):
        extract_pdf(pdf_path)


def test_extract_pdf_rejects_missing_file(tmp_path: Path) -> None:
    with pytest.raises(PdfNotFoundError):
        extract_pdf(tmp_path / "missing.pdf")
