from pathlib import Path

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
ORIGINAL_DENSE_HITS = search_module._dense_hits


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


def test_optional_diagnostics_preserve_retrieval_results_and_record_branch_scores():
    query = "salt intake 5 g/day"
    expected = search_module.hybrid_search(query, k=3)
    diagnostics = {}

    observed = search_module.hybrid_search(query, k=3, diagnostics=diagnostics)

    assert observed == expected
    assert set(diagnostics["branches"]) == {"dense_vi", "bm25_vi"}
    assert diagnostics["branches"]["dense_vi"][0]["rank"] == 1
    assert diagnostics["rrf_ranked"][0]["rrf_score"] > 0
    assert diagnostics["rrf_ranked"][0]["contributions"]
    assert diagnostics["final_top_k"] == [
        {
            "rank": item["rank"],
            "chunk_id": item["metadata"]["chunk_id"],
            "document_id": (
                item["metadata"].get("document_id")
                or item["metadata"].get("doc_id")
            ),
            "page_start": item["metadata"]["page_start"],
            "page_end": item["metadata"]["page_end"],
            "rrf_score": item["score"],
            "rerank_score": None,
        }
        for item in observed
    ]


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


def test_dense_search_returns_results_without_telemetry(monkeypatch):
    class FakeCollection:
        def query(self, **kwargs):
            assert kwargs["n_results"] == 1
            return {
                "ids": [["chunk-a"]],
                "documents": [["salt guidance"]],
                "metadatas": [[
                    {
                        "chunk_id": "chunk-a",
                        "doc_id": "doc-a",
                        "page_start": 3,
                        "page_end": 3,
                        "language": "en",
                    }
                ]],
                "distances": [[0.25]],
            }

    monkeypatch.setattr(
        search_module, "get_chroma_collection", lambda **_: FakeCollection()
    )
    monkeypatch.setattr(search_module, "encode_query", lambda _: [0.1, 0.2])
    monkeypatch.setattr(search_module, "_dense_hits", ORIGINAL_DENSE_HITS)

    results = search_module.search(
        "salt guidance",
        k=1,
        persist_directory=Path("test-db"),
        collection_name="test-collection",
    )

    assert len(results) == 1
    assert results[0]["text"] == "salt guidance"
    assert results[0]["score"] == 0.75
    assert results[0]["metadata"]["chunk_id"] == "chunk-a"


def test_dense_only_hybrid_path_returns_same_results_with_diagnostics(monkeypatch):
    expected = [
        {
            "rank": 1,
            "score": 0.75,
            "text": "salt guidance",
            "citation": "Salt guidance (en), tr. 3-3",
            "metadata": {
                "chunk_id": "chunk-a",
                "doc_id": "doc-a",
                "page_start": 3,
                "page_end": 3,
            },
        }
    ]
    monkeypatch.setattr(search_module, "HYBRID_ENABLED", False)
    monkeypatch.setattr(search_module, "search", lambda *_args, **_kwargs: expected)
    diagnostics = {}

    results = search_module.hybrid_search(
        "salt guidance", k=1, diagnostics=diagnostics
    )

    assert results == expected
    assert diagnostics["hybrid_enabled"] is False
    assert diagnostics["final_top_k"][0]["chunk_id"] == "chunk-a"
