from pathlib import Path

import pytest
from docx import Document as OpenDocx

from app.core.config import Settings
from app.services.document.errors import (
    DocumentNotFoundError,
    EmptyDocumentError,
    UnsupportedFileTypeError,
)
from app.services.document.ingestion_service import DocumentIngestionService
from app.services.document.loaders import load_folder


def _settings(**overrides: object) -> Settings:
    return Settings(
        chunk_size=1000,
        chunk_overlap=100,
        _env_file=None,
        **overrides,
    )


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


def test_txt_loading_preserves_document_metadata(tmp_path: Path) -> None:
    document_path = tmp_path / "huong-dan.txt"
    document_path.write_text("# Nhu cầu nước\nNgười trưởng thành nên uống đủ nước mỗi ngày.", encoding="utf-8")
    service = DocumentIngestionService(_settings())

    result = service.ingest(
        document_path,
        source="https://example.org/huong-dan",
        document_id="official-guidance",
    )

    assert result.document.file_type == "txt"
    assert result.document.document_id == "official-guidance"
    assert result.chunks[0].metadata.document_name == "huong-dan.txt"
    assert result.chunks[0].metadata.source == "https://example.org/huong-dan"
    assert result.chunks[0].metadata.section == "Nhu cầu nước"
    assert result.chunks[0].metadata.page_number is None


def test_docx_loading_extracts_heading_and_text(tmp_path: Path) -> None:
    document_path = tmp_path / "dinh-duong.docx"
    document = OpenDocx()
    document.add_heading("Thành phần dinh dưỡng", level=1)
    document.add_paragraph("Gạo tẻ cung cấp 344 kcal trên 100 g.")
    document.save(document_path)
    service = DocumentIngestionService(_settings())

    result = service.ingest(document_path)

    assert result.document.file_type == "docx"
    assert result.chunks[0].metadata.section == "Thành phần dinh dưỡng"
    assert "344 kcal" in result.chunks[0].text


def test_pdf_loading_extracts_text_and_page_number(tmp_path: Path) -> None:
    document_path = tmp_path / "nutrition-guidance.pdf"
    _write_minimal_pdf(document_path, "Nutrition guidance")
    service = DocumentIngestionService(_settings())

    result = service.ingest(document_path)

    assert result.document.file_type == "pdf"
    assert "Nutrition guidance" in result.chunks[0].text
    assert result.chunks[0].metadata.page_number == 1
    assert result.chunks[0].metadata.section is None


def test_empty_document_is_rejected(tmp_path: Path) -> None:
    document_path = tmp_path / "empty.txt"
    document_path.write_text("   \n\n", encoding="utf-8")
    service = DocumentIngestionService(_settings())

    with pytest.raises(EmptyDocumentError):
        service.ingest(document_path)


def test_unsupported_file_type_is_rejected(tmp_path: Path) -> None:
    document_path = tmp_path / "food-data.xlsx"
    document_path.write_bytes(b"not-an-excel-file")
    service = DocumentIngestionService(_settings())

    with pytest.raises(UnsupportedFileTypeError, match=".xlsx"):
        service.ingest(document_path)


def test_vietnamese_text_is_preserved(tmp_path: Path) -> None:
    expected_text = "Người trưởng thành nên uống đủ nước mỗi ngày."
    document_path = tmp_path / "tieng-viet.txt"
    document_path.write_text(expected_text, encoding="utf-8")
    service = DocumentIngestionService(_settings())

    result = service.ingest(document_path)

    assert result.chunks[0].text == expected_text


def test_load_folder_multiple_formats(tmp_path: Path) -> None:
    folder = tmp_path / "multi_docs"
    folder.mkdir()

    # Tạo 1 file TXT
    (folder / "doc1.txt").write_text("Noi dung van ban 1", encoding="utf-8")

    # Tạo 1 file DOCX
    docx_doc = OpenDocx()
    docx_doc.add_paragraph("Noi dung van ban 2")
    docx_doc.save(folder / "doc2.docx")

    # Tạo 1 file PDF
    _write_minimal_pdf(folder / "doc3.pdf", "Noi dung van ban 3")

    # Load folder
    result = load_folder(folder)
    assert result.total_files_scanned == 3
    assert result.loaded_count == 3
    assert result.skipped_count == 0
    loaded_names = {d.document_name for d in result.documents}
    assert loaded_names == {"doc1.txt", "doc2.docx", "doc3.pdf"}


def test_load_folder_with_unsupported_and_empty_files(tmp_path: Path) -> None:
    folder = tmp_path / "mixed_docs"
    folder.mkdir()

    # File hợp lệ
    (folder / "valid.txt").write_text("Tai lieu hop le", encoding="utf-8")

    # File không hỗ trợ định dạng (.xlsx, .csv)
    (folder / "data.xlsx").write_bytes(b"spreadsheet")

    # File rỗng
    (folder / "empty.txt").write_text("   \n", encoding="utf-8")

    result = load_folder(folder)
    assert result.total_files_scanned == 3
    assert result.loaded_count == 1
    assert result.skipped_count == 2
    assert result.documents[0].document_name == "valid.txt"


def test_load_folder_nonexistent_raises_error(tmp_path: Path) -> None:
    missing = tmp_path / "nonexistent_dir"
    with pytest.raises(DocumentNotFoundError):
        load_folder(missing)


def test_ingest_folder_end_to_end(tmp_path: Path) -> None:
    folder = tmp_path / "ingest_dir"
    folder.mkdir()

    (folder / "reg1.txt").write_text("# Dieu 1\nSinh vien can hoan thanh chuong trinh.", encoding="utf-8")
    _write_minimal_pdf(folder / "reg2.pdf", "Dieu 2: Diem tich luy toi thieu.")

    service = DocumentIngestionService(_settings())
    ingestion_results = service.ingest_folder(folder)

    assert len(ingestion_results) == 2
    for item in ingestion_results:
        assert len(item.chunks) > 0
        assert item.document.document_name in {"reg1.txt", "reg2.pdf"}
