import unicodedata
from collections.abc import Sequence
from pathlib import Path

import pytest

from app.services.pdf_rag.errors import PdfRagError
from app.services.pdf_rag.pipeline import PdfRagPipeline


class FakeEmbeddingService:
    """Deterministic 3-dimension embeddings for pipeline tests."""

    def __init__(self) -> None:
        self.queries: list[str] = []

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        return [self._vector(text) for text in texts]

    def embed_query(self, text: str) -> list[float]:
        self.queries.append(text)
        return self._vector(text)

    @staticmethod
    def _vector(text: str) -> list[float]:
        lowered = text.casefold()
        return [
            1.0 if "fiber" in lowered else 0.0,
            1.0 if "calcium" in lowered else 0.0,
            1.0,
        ]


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


def _pipeline(
    tmp_path: Path,
    embedding_service: FakeEmbeddingService | None = None,
) -> PdfRagPipeline:
    return PdfRagPipeline(
        pdf_root=tmp_path / "data",
        persist_directory=tmp_path / "artifacts" / "chroma",
        collection_name="test_pdf_pipeline",
        embedding_service=embedding_service or FakeEmbeddingService(),
        chunk_size=100,
        chunk_overlap=10,
        embedding_batch_size=2,
    )


def test_pipeline_builds_index_from_pdfs_only(tmp_path: Path) -> None:
    pdf_root = tmp_path / "data"
    pdf_root.mkdir()
    _write_minimal_pdf(
        pdf_root / "fiber.pdf",
        "Fiber is found in vegetables, fruit, nuts and whole grains. Fiber helps digestion.",
    )
    _write_minimal_pdf(
        pdf_root / "calcium.pdf",
        "Calcium builds strong bones and teeth. Dairy products are a good source of calcium.",
    )
    (pdf_root / "notes.txt").write_text("This legacy format must be ignored.", encoding="utf-8")
    pipeline = _pipeline(tmp_path)

    report = pipeline.build()

    assert report.pdf_files_found == 2
    assert report.documents_indexed == 2
    assert report.chunks_indexed >= 2
    assert report.errors == ()
    assert pipeline.count() == report.chunks_indexed


def test_pipeline_build_is_idempotent(tmp_path: Path) -> None:
    pdf_root = tmp_path / "data"
    pdf_root.mkdir()
    _write_minimal_pdf(pdf_root / "fiber.pdf", "Fiber helps digestion and heart health.")
    pipeline = _pipeline(tmp_path)

    first = pipeline.build()
    second = pipeline.build()

    assert first.chunks_indexed == second.chunks_indexed
    assert pipeline.count() == first.chunks_indexed


def test_pipeline_ask_returns_page_metadata(tmp_path: Path) -> None:
    pdf_root = tmp_path / "data"
    pdf_root.mkdir()
    _write_minimal_pdf(
        pdf_root / "fiber.pdf",
        "Fiber is found in vegetables, fruit and whole grains. Fiber helps digestion.",
    )
    pipeline = _pipeline(tmp_path)
    pipeline.build()

    hits = pipeline.ask("What foods contain fiber?", top_k=1)

    assert len(hits) == 1
    assert hits[0].metadata["source_path"] == "fiber.pdf"
    assert hits[0].metadata["page_start"] == 1
    assert "Fiber" in hits[0].text


def test_pipeline_rejects_blank_question(tmp_path: Path) -> None:
    pipeline = _pipeline(tmp_path)

    with pytest.raises(ValueError):
        pipeline.ask("   ")


def test_pipeline_normalizes_vietnamese_question_to_nfc(tmp_path: Path) -> None:
    embedding_service = FakeEmbeddingService()
    pipeline = _pipeline(tmp_path, embedding_service)

    pipeline.ask("Cha\u0300o mu\u0300a he\u0300, châ\u0301t xơ co\u0301 ơ\u0309 đâu?")

    assert embedding_service.queries
    assert unicodedata.is_normalized("NFC", embedding_service.queries[0])


def test_pipeline_build_fails_when_no_pdfs_exist(tmp_path: Path) -> None:
    pipeline = _pipeline(tmp_path)
    (tmp_path / "data").mkdir()

    with pytest.raises(PdfRagError):
        pipeline.build()
