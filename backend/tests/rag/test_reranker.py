from app.rag import reranker


def test_rerank_reorders_candidates_by_score(monkeypatch):
    monkeypatch.setattr(
        reranker,
        "rerank_scores",
        lambda query, texts, model_name=None: [0.1, 0.9, 0.4],
    )
    hits = [
        {"chunk_id": "a", "text": "irrelevant", "rank": 1},
        {"chunk_id": "b", "text": "highly relevant", "rank": 2},
        {"chunk_id": "c", "text": "partly relevant", "rank": 3},
    ]

    results = reranker.rerank("salt", hits, top_k=2)

    assert [item["chunk_id"] for item in results] == ["b", "c"]
    assert [item["rank"] for item in results] == [1, 2]
    assert results[0]["rerank_score"] == 0.9


def test_rerank_keeps_metadata_and_handles_empty_input(monkeypatch):
    monkeypatch.setattr(
        reranker, "rerank_scores", lambda query, texts, model_name=None: [0.5]
    )
    hits = [{"chunk_id": "a", "text": "x", "metadata": {"doc_id": "doc"}}]

    results = reranker.rerank("q", hits, top_k=1)

    assert results[0]["metadata"] == {"doc_id": "doc"}
    assert reranker.rerank("q", [], top_k=3) == []
