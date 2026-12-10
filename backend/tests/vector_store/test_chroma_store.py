from pathlib import Path
from typing import cast

import pytest
from chromadb.api import ClientAPI

from app.services.document.models import DocumentChunk, DocumentMetadata
from app.services.vector_store.chroma_store import (
    ChromaVectorStore,
    serialize_chunk_metadata,
)


def _chunk(
    chunk_id: str,
    text: str,
    *,
    document_id: str = "document-1",
    page_number: int | None = 1,
    audience: str | None = "Người trưởng thành",
    region: str | None = "Việt Nam",
) -> DocumentChunk:
    return DocumentChunk(
        chunk_id=chunk_id,
        chunk_index=int(chunk_id.rsplit("-", 1)[-1]),
        text=text,
        metadata=DocumentMetadata(
            document_id=document_id,
            document_name="dinh-duong.pdf",
            file_type="pdf",
            title="Dinh dưỡng cơ bản",
            document_type="nutrition_guideline",
            source_url=None,
            provenance_type="derived_from_official_web",
            version=None,
            published_date=None,
            effective_date=None,
            status="unknown",
            issuing_authority="Bộ Y tế Việt Nam",
            publisher="Bộ Y tế Việt Nam",
            audience=audience,
            region=region,
            page_number=page_number,
            section=None,
        ),
    )


def _store(tmp_path: Path) -> ChromaVectorStore:
    return ChromaVectorStore(
        persist_directory=tmp_path / "chroma",
        collection_name="test_collection",
    )


class _NegativeDistanceCollection:
    def count(self) -> int:
        return 1

    def query(self, **_: object) -> dict[str, object]:
        return {
            "ids": [["chunk-0"]],
            "documents": [["exactly matching text"]],
            "metadatas": [[{"document_id": "document-1"}]],
            "distances": [[-1.0728836059570312e-06]],
        }


class _NegativeDistanceClient:
    def __init__(self) -> None:
        self.collection = _NegativeDistanceCollection()

    def get_or_create_collection(self, **_: object) -> _NegativeDistanceCollection:
        return self.collection


def test_collection_is_created_and_persisted(tmp_path: Path) -> None:
    store = _store(tmp_path)

    assert store.collection_name == "test_collection"
    assert store.count() == 0
    assert (tmp_path / "chroma").exists()


def test_vectors_are_available_after_reopening_persistent_store(tmp_path: Path) -> None:
    store = _store(tmp_path)
    store.replace_document([_chunk("chunk-0", "nội dung")], [[1.0, 0.0]])

    reopened_store = _store(tmp_path)

    assert reopened_store.count() == 1
    assert reopened_store.search([1.0, 0.0], top_k=1)[0].chunk_id == "chunk-0"


def test_vector_insertion_and_similarity_search(tmp_path: Path) -> None:
    store = _store(tmp_path)
    chunks = [_chunk("chunk-0", "khẩu phần cân bằng"), _chunk("chunk-1", "an toàn thực phẩm")]
    store.replace_document(chunks, [[1.0, 0.0], [0.0, 1.0]])

    results = store.search([1.0, 0.0], top_k=1)

    assert store.count() == 2
    assert len(results) == 1
    assert results[0].chunk_id == "chunk-0"
    assert results[0].text == "khẩu phần cân bằng"
    assert results[0].distance == pytest.approx(0.0)


def test_tiny_negative_cosine_distance_is_clamped_to_zero(tmp_path: Path) -> None:
    store = ChromaVectorStore(
        persist_directory=tmp_path / "chroma",
        collection_name="test_collection",
        client=cast(ClientAPI, _NegativeDistanceClient()),
    )

    result = store.search([1.0, 0.0], top_k=1)[0]

    assert result.distance == 0.0
    assert result.relevance_score == 1.0


def test_metadata_preserves_values_and_filters_nulls(tmp_path: Path) -> None:
    chunk = _chunk("chunk-0", "nội dung")

    metadata = serialize_chunk_metadata(chunk)

    assert metadata["page_number"] == 1
    assert metadata["provenance_type"] == "derived_from_official_web"
    assert metadata["publisher"] == "Bộ Y tế Việt Nam"
    assert metadata["audience"] == "Người trưởng thành"
    assert metadata["region"] == "Việt Nam"
    assert metadata["chunk_id"] == "chunk-0"
    assert "source_url" not in metadata
    assert "version" not in metadata
    assert "program" not in metadata
    assert "cohort" not in metadata
    assert "section" not in metadata


def test_repeated_upsert_is_duplicate_safe(tmp_path: Path) -> None:
    store = _store(tmp_path)
    chunks = [_chunk("chunk-0", "nội dung cũ")]

    store.replace_document(chunks, [[1.0, 0.0]])
    store.replace_document(chunks, [[1.0, 0.0]])

    assert store.count() == 1
    assert store.ids_for_document("document-1") == ("chunk-0",)


def test_same_chunk_id_upsert_updates_manifest_metadata(tmp_path: Path) -> None:
    store = _store(tmp_path)
    store.replace_document(
        [_chunk("chunk-0", "nội dung", region="Việt Nam")],
        [[1.0, 0.0]],
    )

    store.replace_document(
        [_chunk("chunk-0", "nội dung", region="Đông Nam Á")],
        [[1.0, 0.0]],
    )
    result = store.search([1.0, 0.0], top_k=1)[0]

    assert store.count() == 1
    assert result.metadata["region"] == "Đông Nam Á"


def test_reindex_removes_stale_chunk_ids_and_updates_metadata(tmp_path: Path) -> None:
    store = _store(tmp_path)
    store.replace_document(
        [_chunk("chunk-0", "cũ"), _chunk("chunk-1", "cũ thứ hai")],
        [[1.0, 0.0], [0.8, 0.2]],
    )

    store.replace_document(
        [_chunk("chunk-2", "nội dung mới", region="Đông Nam Á")],
        [[1.0, 0.0]],
    )
    results = store.search([1.0, 0.0], top_k=5)

    assert store.ids_for_document("document-1") == ("chunk-2",)
    assert results[0].metadata["region"] == "Đông Nam Á"


def test_document_deletion_is_explicit(tmp_path: Path) -> None:
    store = _store(tmp_path)
    store.replace_document([_chunk("chunk-0", "nội dung")], [[1.0, 0.0]])

    deleted = store.delete_document("document-1")

    assert deleted == 1
    assert store.count() == 0


def test_collection_recreation_requires_confirmation(tmp_path: Path) -> None:
    store = _store(tmp_path)
    store.replace_document([_chunk("chunk-0", "nội dung")], [[1.0, 0.0]])

    with pytest.raises(ValueError, match="confirm=True"):
        store.recreate_collection()

    store.recreate_collection(confirm=True)
    assert store.count() == 0
