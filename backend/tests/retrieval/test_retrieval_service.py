from pathlib import Path

import pytest

from app.services.document.models import DocumentChunk, DocumentMetadata
from app.services.embedding.errors import EmptyEmbeddingInputError
from app.services.retrieval.service import SimilaritySearchService
from app.services.retrieval.query_expansion import expand_retrieval_queries
from app.services.vector_store.chroma_store import ChromaVectorStore


class QueryEmbeddingService:
    model_name = "fake-query-embedding"

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [[1.0, 0.0] for _ in texts]

    def embed_query(self, text: str) -> list[float]:
        return [1.0, 0.0]


def _chunk(chunk_id: str, text: str) -> DocumentChunk:
    return DocumentChunk(
        chunk_id=chunk_id,
        chunk_index=int(chunk_id.rsplit("-", 1)[-1]),
        text=text,
        metadata=DocumentMetadata(
            document_id="document-1",
            document_name="huong-dan.pdf",
            file_type="pdf",
            title="Hướng dẫn dinh dưỡng",
            page_number=1,
            provenance_type="official_document",
        ),
    )


def _service(tmp_path: Path) -> SimilaritySearchService:
    store = ChromaVectorStore(
        persist_directory=tmp_path / "chroma",
        collection_name="retrieval_test",
    )
    store.replace_document(
        [
            _chunk("chunk-0", "Nhu cầu nước mỗi ngày"),
            _chunk("chunk-1", "Khẩu phần ăn cân bằng"),
            _chunk("chunk-2", "Chỉ số BMI"),
        ],
        [[1.0, 0.0], [0.8, 0.2], [0.0, 1.0]],
    )
    return SimilaritySearchService(
        embedding_service=QueryEmbeddingService(),
        vector_store=store,
        default_top_k=2,
    )


def test_retrieval_uses_default_and_explicit_top_k(tmp_path: Path) -> None:
    service = _service(tmp_path)

    default_results = service.search("nhu cầu nước mỗi ngày")
    one_result = service.search("nhu cầu nước mỗi ngày", top_k=1)

    assert len(default_results) == 2
    assert len(one_result) == 1
    assert one_result[0].chunk_id == "chunk-0"


def test_retrieval_result_contains_text_score_and_source_metadata(
    tmp_path: Path,
) -> None:
    result = _service(tmp_path).search("nhu cầu nước mỗi ngày", top_k=1)[0]

    assert result.text == "Nhu cầu nước mỗi ngày"
    assert result.distance == pytest.approx(0.0)
    assert result.relevance_score == pytest.approx(1.0)
    assert result.metadata["document_name"] == "huong-dan.pdf"
    assert result.metadata["page_number"] == 1
    assert result.metadata["provenance_type"] == "official_document"


def test_empty_query_is_rejected(tmp_path: Path) -> None:
    service = _service(tmp_path)

    with pytest.raises(EmptyEmbeddingInputError):
        service.search("   ")


def test_balanced_meal_search_embeds_original_and_expansions_as_one_batch(tmp_path: Path) -> None:
    class CapturingEmbeddings(QueryEmbeddingService):
        def __init__(self) -> None:
            self.queries: list[str] = []

        def embed_documents(self, texts: list[str]) -> list[list[float]]:
            self.queries = list(texts)
            return [[1.0, 0.0] for _ in texts]

    embeddings = CapturingEmbeddings()
    store = ChromaVectorStore(
        persist_directory=tmp_path / "expanded-chroma",
        collection_name="expanded_retrieval_test",
    )
    store.replace_document([_chunk("chunk-0", "Khẩu phần ăn cân bằng")], [[1.0, 0.0]])
    service = SimilaritySearchService(
        embedding_service=embeddings,
        vector_store=store,
        default_top_k=3,
    )
    query = "Một khẩu phần ăn cân bằng gồm những nhóm thực phẩm nào?"

    result = service.search(query)

    assert tuple(embeddings.queries) == expand_retrieval_queries(query)
    assert len(result) == 1
    assert result[0].text == "Khẩu phần ăn cân bằng"


def test_search_embeds_both_original_and_translated_query(tmp_path: Path) -> None:
    class CapturingEmbeddings(QueryEmbeddingService):
        def __init__(self) -> None:
            self.queries: list[str] = []

        def embed_documents(self, texts: list[str]) -> list[list[float]]:
            self.queries = list(texts)
            return [[1.0, 0.0] for _ in texts]

    class Translator:
        def translate(self, query: str) -> str:
            assert query == "Tôi muốn ăn thêm chất xơ"
            return "I want to eat more dietary fiber"

    embeddings = CapturingEmbeddings()
    store = ChromaVectorStore(
        persist_directory=tmp_path / "translated-chroma",
        collection_name="translated_retrieval_test",
    )
    store.replace_document([_chunk("chunk-0", "Dietary fiber helps digestion")], [[1.0, 0.0]])
    service = SimilaritySearchService(
        embedding_service=embeddings,
        vector_store=store,
        default_top_k=3,
        query_translator=Translator(),
    )

    result = service.search("Tôi muốn ăn thêm chất xơ")

    assert "Tôi muốn ăn thêm chất xơ" in embeddings.queries
    assert "I want to eat more dietary fiber" in embeddings.queries
    assert result[0].text == "Dietary fiber helps digestion"


def test_cross_contamination_query_adds_english_safety_searches() -> None:
    from app.services.retrieval.query_expansion import expand_retrieval_queries

    expanded = expand_retrieval_queries(
        "Tôi nên để riêng thịt sống với thức ăn đã nấu để tránh nhiễm chéo"
    )

    assert expanded[0].startswith("Tôi nên để riêng")
    assert any("cross contamination" in query for query in expanded)
    assert any("raw meat" in query and "cooked" in query for query in expanded)
