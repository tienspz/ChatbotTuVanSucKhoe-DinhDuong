from pathlib import Path

from app.services.document.models import DocumentChunk, DocumentMetadata
from app.services.embedding.errors import EmbeddingProviderError
from app.services.indexing.service import IndexingService
from app.services.vector_store.chroma_store import ChromaVectorStore


class FakeEmbeddingService:
    model_name = "fake-embedding"

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        if any("FAIL" in text for text in texts):
            raise EmbeddingProviderError("simulated provider failure")
        return [[float(len(text)), 1.0] for text in texts]

    def embed_query(self, text: str) -> list[float]:
        return self.embed_documents([text])[0]


def _chunk(chunk_id: str, text: str, document_id: str) -> DocumentChunk:
    return DocumentChunk(
        chunk_id=chunk_id,
        chunk_index=int(chunk_id.rsplit("-", 1)[-1]),
        text=text,
        metadata=DocumentMetadata(
            document_id=document_id,
            document_name=f"{document_id}.txt",
            file_type="txt",
        ),
    )


def _service(tmp_path: Path) -> tuple[IndexingService, ChromaVectorStore]:
    store = ChromaVectorStore(
        persist_directory=tmp_path / "chroma",
        collection_name="indexing_test",
    )
    return (
        IndexingService(
            embedding_service=FakeEmbeddingService(),
            vector_store=store,
            embedding_batch_size=2,
        ),
        store,
    )


def test_successful_indexing_reports_statistics(tmp_path: Path) -> None:
    service, store = _service(tmp_path)
    chunks = [
        _chunk("a-0", "dinh dưỡng", "document-a"),
        _chunk("a-1", "khẩu phần", "document-a"),
    ]

    result = service.index(chunks)

    assert result.total_chunks == 2
    assert result.indexed_chunks == 2
    assert result.skipped_chunks == 0
    assert result.failed_chunks == 0
    assert result.document_ids_processed == ("document-a",)
    assert store.count() == 2


def test_partial_document_failure_is_reported(tmp_path: Path) -> None:
    service, store = _service(tmp_path)
    chunks = [
        _chunk("a-0", "dinh dưỡng", "document-a"),
        _chunk("b-0", "FAIL", "document-b"),
    ]

    result = service.index(chunks)

    assert result.indexed_chunks == 1
    assert result.failed_chunks == 1
    assert result.document_ids_processed == ("document-a", "document-b")
    assert len(result.errors) == 1
    assert "document-b" in result.errors[0]
    assert store.count() == 1


def test_repeated_indexing_is_duplicate_safe(tmp_path: Path) -> None:
    service, store = _service(tmp_path)
    chunks = [_chunk("a-0", "dinh dưỡng", "document-a")]

    first = service.index(chunks)
    second = service.index(chunks)

    assert first.indexed_chunks == 1
    assert second.indexed_chunks == 1
    assert store.count() == 1


def test_duplicate_and_empty_chunks_are_skipped(tmp_path: Path) -> None:
    service, store = _service(tmp_path)
    valid = _chunk("a-0", "dinh dưỡng", "document-a")
    duplicate = valid.model_copy(update={"text": "duplicate"})
    empty = _chunk("a-1", "  ", "document-a")

    result = service.index([valid, duplicate, empty])

    assert result.total_chunks == 3
    assert result.indexed_chunks == 1
    assert result.skipped_chunks == 2
    assert result.failed_chunks == 0
    assert store.count() == 1
