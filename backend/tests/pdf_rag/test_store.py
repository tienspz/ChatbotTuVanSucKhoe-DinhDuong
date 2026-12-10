from pathlib import Path

from app.services.pdf_rag.models import PdfChunk
from app.services.pdf_rag.store import PdfChromaStore


def _chunk(*, chunk_id: str, text: str, page: int, index: int = 0) -> PdfChunk:
    return PdfChunk(
        chunk_id=chunk_id,
        document_id="doc-1",
        source_path="corpus/doc-1.pdf",
        title="Tài liệu dinh dưỡng",
        chunk_index=index,
        page_start=page,
        page_end=page,
        text=text,
    )


def test_store_upserts_and_searches_by_similarity(tmp_path: Path) -> None:
    store = PdfChromaStore(
        persist_directory=tmp_path / "chroma",
        collection_name="test_pdf_store",
    )
    chunks = (
        _chunk(chunk_id="fiber", text="Fiber helps digestion.", page=1),
        _chunk(chunk_id="calcium", text="Calcium builds strong bones.", page=2, index=1),
    )

    store.upsert_chunks(chunks, [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0]])
    hits = store.search([0.9, 0.1, 0.0], top_k=2)

    assert store.count() == 2
    assert hits[0].chunk_id == "fiber"
    assert hits[0].metadata["page_start"] == 1
    assert hits[0].metadata["source_path"] == "corpus/doc-1.pdf"
    assert hits[0].metadata["title"] == "Tài liệu dinh dưỡng"
    assert hits[1].chunk_id == "calcium"


def test_store_replaces_stale_chunks_for_the_same_document(tmp_path: Path) -> None:
    store = PdfChromaStore(
        persist_directory=tmp_path / "chroma",
        collection_name="test_pdf_replace",
    )
    first = (
        _chunk(chunk_id="old-1", text="Old one.", page=1),
        _chunk(chunk_id="old-2", text="Old two.", page=2, index=1),
    )
    store.upsert_chunks(first, [[1.0, 0.0], [0.0, 1.0]])

    replacement = (_chunk(chunk_id="new-1", text="New one.", page=1),)
    store.upsert_chunks(replacement, [[1.0, 0.0]])

    assert store.count() == 1
    assert store.search([1.0, 0.0], top_k=5)[0].chunk_id == "new-1"


def test_store_returns_empty_results_for_empty_collection(tmp_path: Path) -> None:
    store = PdfChromaStore(
        persist_directory=tmp_path / "chroma",
        collection_name="test_pdf_empty",
    )

    assert store.search([1.0, 0.0], top_k=5) == ()
