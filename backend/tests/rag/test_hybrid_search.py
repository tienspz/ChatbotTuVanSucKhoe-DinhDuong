import pytest

from app.rag import search as search_module
from app.rag.bm25_index import Bm25Index, tokenize


CHUNKS = [
    {
        "chunk_id": "a",
        "doc_id": "doc-a",
        "doctype": "01_clinical_guidelines",
        "language": "en",
        "text": "Keep salt intake to less than 5 g/day to reduce blood pressure.",
        "title": "Salt guidance",
        "page_start": 3,
        "page_end": 3,
    },
    {
        "chunk_id": "b",
        "doc_id": "doc-b",
        "doctype": "02_dietary_reference",
        "language": "en",
        "text": "Dietary fibre improves glycemic control in diabetes management.",
        "title": "Fibre review",
        "page_start": 9,
        "page_end": 9,
    },
    {
        "chunk_id": "c",
        "doc_id": "doc-c",
        "doctype": "01_clinical_guidelines",
        "language": "vi",
        "text": "Hạn chế muối dưới 5 g mỗi ngày cho người tăng huyết áp.",
        "title": "Hướng dẫn tăng huyết áp",
        "page_start": 1,
        "page_end": 1,
    },
]


def _hit(chunk, score=0.5):
    return {
        "chunk_id": chunk["chunk_id"],
        "text": chunk["text"],
        "metadata": dict(chunk),
        "score": score,
    }


def test_tokenizer_keeps_vietnamese_diacritics_and_numbers():
    tokens = tokenize("Hạn chế muối dưới 5 g mỗi ngày")

    assert "muối" in tokens
    assert "5" in tokens
    assert "g" in tokens


def test_bm25_ranks_lexical_match_first():
    index = Bm25Index(CHUNKS)

    results = index.search("salt intake 5 g/day", k=3)

    assert results
    assert results[0].chunk_id == "a"


def test_bm25_applies_metadata_filters():
    index = Bm25Index(CHUNKS)

    results = index.search(
        "salt sodium", k=3, where={"doctype": {"$in": ["02_dietary_reference"]}}
    )

    assert all(hit.chunk["doctype"] == "02_dietary_reference" for hit in results)


@pytest.fixture(autouse=True)
def _patch_pipeline(monkeypatch):
    monkeypatch.setattr(search_module, "HYBRID_ENABLED", True)
    monkeypatch.setattr(search_module, "RERANK_ENABLED", False)
    monkeypatch.setattr(search_module, "collection_count", lambda **_: len(CHUNKS))
    monkeypatch.setattr(
        search_module,
        "get_bm25_index",
        lambda *args, **kwargs: Bm25Index(CHUNKS),
    )

    def fake_dense(text, k, where_filter, persist_directory, collection_name, available):
        if "diabetes" in text.casefold():
            return [_hit(CHUNKS[1])]
        return [_hit(CHUNKS[2]), _hit(CHUNKS[0])]

    monkeypatch.setattr(search_module, "_dense_hits", fake_dense)


def test_hybrid_search_fuses_dense_and_bm25_with_rrf():
    results = search_module.hybrid_search("salt intake 5 g/day", k=3)

    ids = [item["metadata"].get("chunk_id") for item in results]
    assert "a" in ids
    assert all("metadata" in item and "citation" in item for item in results)


def test_hybrid_search_uses_translated_query_for_english_corpus():
    results = search_module.hybrid_search(
        "hạn chế muối bao nhiêu mỗi ngày", k=3, translated_query="salt intake limit per day"
    )

    ids = [item["metadata"].get("chunk_id") for item in results]
    assert "a" in ids


def test_hybrid_search_degrades_to_dense_when_bm25_is_empty(monkeypatch):
    monkeypatch.setattr(
        search_module, "get_bm25_index", lambda *args, **kwargs: Bm25Index([])
    )

    results = search_module.hybrid_search("lọc máu chu kỳ", k=2)

    assert results
