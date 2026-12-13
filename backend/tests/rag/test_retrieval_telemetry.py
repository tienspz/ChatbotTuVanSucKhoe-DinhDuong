from app.services.retrieval import rag_search
from app.services.advisor.errors import AdvisorRateLimitError
from app.services.retrieval.rag_search import QueryTranslationFailedError


def test_service_diagnostics_record_runtime_queries_without_changing_hits(monkeypatch):
    observed_calls = []
    hit = {
        "chunk_id": "chunk-a",
        "text": "source text",
        "metadata": {
            "chunk_id": "chunk-a",
            "doc_id": "doc-a",
            "page_start": 3,
            "page_end": 3,
        },
        "score": 0.02,
    }

    def fake_hybrid_search(query, **kwargs):
        observed_calls.append((query, kwargs))
        diagnostics = kwargs.get("diagnostics")
        if diagnostics is not None:
            diagnostics["branches"] = {
                "dense_vi": [
                    {
                        "rank": 1,
                        "chunk_id": "chunk-a",
                        "document_id": "doc-a",
                        "page_start": 3,
                        "page_end": 3,
                        "score": 0.7,
                    }
                ]
            }
            diagnostics["final_top_k"] = []
        return [hit]

    monkeypatch.setattr(rag_search, "collection_count", lambda **_: 1)
    monkeypatch.setattr(rag_search, "rag_hybrid_search", fake_hybrid_search)
    query = "WHO khuyến nghị muối bao nhiêu?"
    translated_queries = []

    plain = rag_search.RagKnowledgeSearchService(
        default_top_k=5,
        translator=lambda value: translated_queries.append(value) or "WHO salt recommendation",
    )
    traced = rag_search.RagKnowledgeSearchService(
        default_top_k=5,
        translator=lambda value: translated_queries.append(value) or "WHO salt recommendation",
        diagnostics_enabled=True,
    )

    expected = plain.search(query)
    actual = traced.search(query)

    assert actual == expected
    assert translated_queries == [query, query]
    assert observed_calls[0][1].get("diagnostics") is None
    trace = traced.last_diagnostics
    assert trace is not None
    assert trace["query"] == query
    assert trace["translated_query"] == "WHO salt recommendation"
    assert trace["expansion_queries"]
    assert trace["configuration"]["embedding_model"] == "intfloat/multilingual-e5-base"
    assert trace["configuration"]["collection_name"] == "health_nutrition_kb"
    assert trace["branches"]["dense_vi"][0]["document_id"] == "doc-a"


def test_service_diagnostics_record_translation_rate_limit(monkeypatch):
    def fake_hybrid_search(query, **kwargs):
        return []

    def rate_limited(_query):
        raise AdvisorRateLimitError("Provider quota reached")

    monkeypatch.setattr(rag_search, "collection_count", lambda **_: 1)
    monkeypatch.setattr(rag_search, "rag_hybrid_search", fake_hybrid_search)
    service = rag_search.RagKnowledgeSearchService(
        default_top_k=5,
        translator=rate_limited,
        diagnostics_enabled=True,
    )

    service.search("Question that requires translation")

    assert service.last_diagnostics is not None
    assert service.last_diagnostics["translated_query"] is None
    assert (
        service.last_diagnostics["translation_error_type"]
        == "AdvisorRateLimitError"
    )
    assert service.last_diagnostics["translation_rate_limited"] is True


def test_strict_translation_failure_stops_evaluation_before_retrieval(monkeypatch):
    observed_searches = []

    def fake_hybrid_search(query, **kwargs):
        observed_searches.append(query)
        return []

    def unavailable_translator(_query):
        raise AdvisorRateLimitError("Provider quota reached")

    monkeypatch.setattr(rag_search, "collection_count", lambda **_: 1)
    monkeypatch.setattr(rag_search, "rag_hybrid_search", fake_hybrid_search)
    service = rag_search.RagKnowledgeSearchService(
        default_top_k=5,
        translator=unavailable_translator,
        fail_on_translation_error=True,
    )

    try:
        service.search("A query requiring translation")
    except QueryTranslationFailedError as exc:
        assert str(exc) == "AdvisorRateLimitError"
    else:
        raise AssertionError("strict evaluation must not fall back untranslated")

    assert observed_searches == []
    assert service.last_translation_rate_limited is True
