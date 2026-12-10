import json
from pathlib import Path

from app.core.config import Settings
from app.services.document.ingestion_service import DocumentIngestionService
from app.services.document.manifest import load_dataset_manifest
from app.services.document.models import TrustedDocumentMetadata


def _settings() -> Settings:
    return Settings(chunk_size=1000, chunk_overlap=100, _env_file=None)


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


def test_manifest_metadata_is_attached_and_parser_metadata_is_preserved(
    tmp_path: Path,
) -> None:
    document_path = tmp_path / "raw" / "dinh-duong.txt"
    document_path.parent.mkdir()
    document_path.write_text(
        "# Dinh dưỡng cơ bản\nĂn uống cân bằng giúp duy trì sức khỏe.",
        encoding="utf-8",
    )
    manifest_data = {
        "schema_version": 1,
        "dataset_id": "health-nutrition-vn",
        "dataset_name": "Dinh dưỡng và sức khỏe cộng đồng Việt Nam",
        "scope": {
            "publisher": "Bộ Y tế Việt Nam",
            "audience": "Người trưởng thành",
            "region": "Việt Nam",
            "language": "vi",
        },
        "documents": [
            {
                "file": "raw/dinh-duong.txt",
                "document_id": "trusted-nutrition",
                "title": "Dinh dưỡng cơ bản",
                "document_type": "nutrition_guideline",
                "provenance": {
                    "provenance_type": "official_document",
                    "source_url": "https://viendinhduong.vn",
                    "source_domain": "viendinhduong.vn",
                    "verified_source": True,
                    "original_official_document_available": True,
                },
                "version": None,
                "published_date": None,
                "effective_date": None,
                "status": "active",
                "issuing_authority": "Bộ Y tế Việt Nam",
                "applicability": {
                    "publisher": "Bộ Y tế Việt Nam",
                    "audience": "Người trưởng thành",
                    "region": "Việt Nam",
                },
                "sha256": None,
                "notes": None,
            }
        ],
    }
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(json.dumps(manifest_data), encoding="utf-8")
    loaded_manifest = load_dataset_manifest(manifest_path, data_root=tmp_path)

    result = DocumentIngestionService(_settings()).ingest_manifest_document(
        loaded_manifest,
        "trusted-nutrition",
    )

    assert result.document.document_id == "trusted-nutrition"
    assert result.document.title == "Dinh dưỡng cơ bản"
    assert result.document.provenance_type == "official_document"
    assert result.document.version is None
    assert result.chunks[0].metadata.source_url == "https://viendinhduong.vn"
    assert result.chunks[0].metadata.document_name == "dinh-duong.txt"
    assert result.chunks[0].metadata.section == "Dinh dưỡng cơ bản"
    assert result.chunks[0].metadata.page_number is None
    assert result.chunks[0].metadata.publisher == "Bộ Y tế Việt Nam"
    assert result.chunks[0].metadata.audience == "Người trưởng thành"
    assert result.chunks[0].metadata.region == "Việt Nam"


def test_trusted_metadata_takes_precedence_over_caller_values(tmp_path: Path) -> None:
    document_path = tmp_path / "dinh-duong.txt"
    document_path.write_text("Hướng dẫn dinh dưỡng", encoding="utf-8")
    trusted = TrustedDocumentMetadata(
        document_id="trusted-id",
        title="Tên từ manifest",
        source_url="https://viendinhduong.vn/trusted",
        provenance_type="official_document",
    )

    result = DocumentIngestionService(_settings()).ingest(
        document_path,
        source="https://untrusted.example/source",
        document_id="fallback-id",
        trusted_metadata=trusted,
    )

    assert result.document.document_id == "trusted-id"
    assert result.document.source == "https://viendinhduong.vn/trusted"
    assert result.chunks[0].metadata.title == "Tên từ manifest"


def test_trusted_metadata_preserves_parser_derived_pdf_page_number(
    tmp_path: Path,
) -> None:
    document_path = tmp_path / "dinh-duong.pdf"
    _write_minimal_pdf(document_path, "Nutrition guidance")
    trusted = TrustedDocumentMetadata(
        document_id="trusted-pdf",
        title="Dinh dưỡng cơ bản",
        provenance_type="official_document",
    )

    result = DocumentIngestionService(_settings()).ingest(
        document_path,
        trusted_metadata=trusted,
    )

    assert result.chunks[0].metadata.title == "Dinh dưỡng cơ bản"
    assert result.chunks[0].metadata.page_number == 1
