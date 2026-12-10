import pytest

from app.services.pdf_rag.chunker import chunk_pages
from app.services.pdf_rag.models import PdfPage


def _pages() -> tuple[PdfPage, PdfPage]:
    return (
        PdfPage(page_number=1, text="A" * 60),
        PdfPage(page_number=2, text="B" * 60),
    )


def test_chunk_pages_limits_chunk_size() -> None:
    chunks = chunk_pages(
        _pages(),
        document_id="doc-1",
        source_path="corpus/doc-1.pdf",
        title="Tài liệu 1",
        chunk_size=50,
        chunk_overlap=10,
    )

    assert chunks
    assert all(len(chunk.text) <= 50 for chunk in chunks)
    assert all(chunk.text.strip() == chunk.text for chunk in chunks)


def test_chunk_pages_tracks_page_range_across_page_boundary() -> None:
    chunks = chunk_pages(
        _pages(),
        document_id="doc-1",
        source_path="corpus/doc-1.pdf",
        title="Tài liệu 1",
        chunk_size=100,
        chunk_overlap=10,
    )

    assert chunks[0].page_start == 1
    assert chunks[0].page_end == 1
    assert chunks[1].page_start == 1
    assert chunks[1].page_end == 2
    assert chunks[-1].page_end == 2


def test_chunk_pages_creates_deterministic_ids() -> None:
    first = chunk_pages(
        _pages(),
        document_id="doc-1",
        source_path="corpus/doc-1.pdf",
        title="Tài liệu 1",
        chunk_size=50,
        chunk_overlap=10,
    )
    second = chunk_pages(
        _pages(),
        document_id="doc-1",
        source_path="corpus/doc-1.pdf",
        title="Tài liệu 1",
        chunk_size=50,
        chunk_overlap=10,
    )

    assert [chunk.chunk_id for chunk in first] == [chunk.chunk_id for chunk in second]
    assert len({chunk.chunk_id for chunk in first}) == len(first)


def test_chunk_pages_preserves_source_metadata() -> None:
    chunks = chunk_pages(
        (PdfPage(page_number=3, text="Nội dung trang ba."),),
        document_id="doc-9",
        source_path="corpus/doc-9.pdf",
        title="Tiêu đề PDF",
        chunk_size=100,
        chunk_overlap=0,
    )

    chunk = chunks[0]
    assert chunk.document_id == "doc-9"
    assert chunk.source_path == "corpus/doc-9.pdf"
    assert chunk.title == "Tiêu đề PDF"
    assert chunk.page_start == 3
    assert chunk.page_end == 3
    assert chunk.chunk_index == 0


def test_chunk_pages_rejects_invalid_overlap() -> None:
    with pytest.raises(ValueError):
        chunk_pages(
            _pages(),
            document_id="doc-1",
            source_path="corpus/doc-1.pdf",
            title="Tài liệu 1",
            chunk_size=50,
            chunk_overlap=50,
        )


def test_chunk_pages_rejects_empty_pages() -> None:
    with pytest.raises(ValueError):
        chunk_pages(
            (PdfPage(page_number=1, text="   "),),
            document_id="doc-1",
            source_path="corpus/doc-1.pdf",
            title="Tài liệu 1",
            chunk_size=50,
            chunk_overlap=10,
        )
