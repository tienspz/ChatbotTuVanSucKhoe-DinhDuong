"""Public similarity-search API used by the chatbot backend.

``search`` is the dense-only baseline. ``hybrid_search`` fuses the dense E5
branch with a pure-Python BM25 branch over the original query and, when a
translation is supplied, the English translation (Reciprocal Rank Fusion).
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from app.rag.bm25_index import get_bm25_index
from app.rag.config import (
    CHROMA_DIR,
    COLLECTION_NAME,
    EXACT_PAGE_CONTEXT_CHARS,
    HYBRID_CANDIDATES,
    HYBRID_ENABLED,
    QUERY_EXPANSION_WEIGHT,
    RERANK_ENABLED,
    RERANKER_TOP_N,
    RRF_K,
    TOP_K,
)
from app.rag.vectorstore import collection_count, encode_query, get_chroma_collection


def _build_where(
    *,
    language: str | None,
    doctype: str | None,
    topic: str | None,
    where: dict[str, Any] | None,
) -> dict[str, Any] | None:
    conditions: list[dict[str, Any]] = []
    if language:
        conditions.append({"language": language})
    if doctype:
        conditions.append({"doctype": doctype})
    if topic:
        conditions.append({"topic": topic})
    if where:
        if "$and" in where or "$or" in where:
            conditions.append(where)
        elif len(where) == 1 and next(iter(where)).startswith("$"):
            conditions.append(where)
        else:
            conditions.extend({key: value} for key, value in where.items())
    if not conditions:
        return None
    if len(conditions) == 1:
        return conditions[0]
    return {"$and": conditions}


def _dense_hits(
    text: str,
    k: int,
    where_filter: dict[str, Any] | None,
    persist_directory: Path,
    collection_name: str,
    available: int,
) -> list[dict[str, Any]]:
    if len(text) < 2 or k <= 0:
        return []
    collection = get_chroma_collection(
        persist_directory=persist_directory,
        collection_name=collection_name,
    )
    kwargs: dict[str, Any] = {
        "query_embeddings": [encode_query(text)],
        "n_results": min(k, available),
        "include": ["documents", "metadatas", "distances"],
    }
    if where_filter:
        kwargs["where"] = where_filter
    from app.rag.runtime_lock import RAG_NATIVE_LOCK

    with RAG_NATIVE_LOCK:
        response = collection.query(**kwargs)
    ids = (response.get("ids") or [[]])[0]
    documents = (response.get("documents") or [[]])[0]
    metadatas = (response.get("metadatas") or [[]])[0]
    distances = (response.get("distances") or [[]])[0]
    hits: list[dict[str, Any]] = []
    for chunk_id, document, metadata, distance in zip(
        ids, documents, metadatas, distances, strict=False
    ):
        hits.append(
            {
                "chunk_id": chunk_id,
                "text": document or "",
                "metadata": dict(metadata or {}),
                "score": round(1.0 - float(distance), 4),
            }
        )
    return hits


def _bm25_hits(
    text: str,
    k: int,
    where_filter: dict[str, Any] | None,
    persist_directory: Path,
    collection_name: str,
) -> list[dict[str, Any]]:
    if persist_directory != CHROMA_DIR or collection_name != COLLECTION_NAME:
        # BM25 is built from the active chunks file only.
        return []
    index = get_bm25_index()
    hits: list[dict[str, Any]] = []
    for hit in index.search(text, k=k, where=where_filter):
        hits.append(
            {
                "chunk_id": hit.chunk_id,
                "text": str(hit.chunk.get("text") or ""),
                "metadata": {
                    key: value
                    for key, value in hit.chunk.items()
                    if isinstance(value, (str, int, float, bool))
                },
                "score": hit.score,
            }
        )
    return hits


def _to_results(fused: list[tuple[str, dict[str, Any]]], k: int) -> list[dict]:
    results: list[dict] = []
    for rank, (_chunk_id, hit) in enumerate(fused[:k], start=1):
        meta = dict(hit.get("metadata") or {})
        title = meta.get("title") or meta.get("source_file") or hit.get("chunk_id")
        page_start = meta.get("page_start", "?")
        page_end = meta.get("page_end", page_start)
        language_value = meta.get("language", "?")
        results.append(
            {
                "rank": rank,
                "score": round(float(hit.get("score", 0.0)), 4),
                "text": hit.get("text") or "",
                "citation": f"{title} ({language_value}), tr. {page_start}-{page_end}",
                "metadata": meta,
            }
        )
    return results


def search(
    query: str,
    k: int = TOP_K,
    *,
    language: str | None = None,
    doctype: str | None = None,
    topic: str | None = None,
    where: dict[str, Any] | None = None,
    persist_directory: Path = CHROMA_DIR,
    collection_name: str = COLLECTION_NAME,
) -> list[dict]:
    """Return the k most relevant chunks (dense E5 only) with citation metadata."""
    text = (query or "").strip()
    if len(text) < 2 or k <= 0:
        return []
    available = collection_count(
        persist_directory=persist_directory,
        collection_name=collection_name,
    )
    if available == 0:
        return []
    where_filter = _build_where(
        language=language,
        doctype=doctype,
        topic=topic,
        where=where,
    )
    hits = _dense_hits(
        text, k, where_filter, persist_directory, collection_name, available
    )
    return _to_results([(hit["chunk_id"], hit) for hit in hits], k)


def _page_identity(metadata: dict[str, Any]) -> tuple[str, int]:
    document = str(
        metadata.get("document_id") or metadata.get("doc_id") or ""
    )
    page = int(metadata.get("page_number") or metadata.get("page_start") or 0)
    return document, page


def _exact_phrase_results(
    phrases: Sequence[str], where_filter: dict[str, Any] | None, k: int
) -> list[dict]:
    """Return page-level context for chunks containing a canonical phrase."""
    if not phrases or k <= 0:
        return []
    index = get_bm25_index()
    results: list[dict] = []
    seen_pages: set[tuple[str, int]] = set()
    for phrase in phrases:
        for hit in index.phrase_search(phrase, k=max(k, 10), where=where_filter):
            chunk = hit.chunk
            document = str(chunk.get("doc_id") or "")
            page = int(chunk.get("page_start") or 1)
            identity = (document, page)
            if identity in seen_pages:
                continue
            seen_pages.add(identity)
            siblings = index.page_chunks(document, page) or [chunk]
            anchor_text = str(chunk.get("text") or "")
            other_text = [
                str(item.get("text") or "")
                for item in siblings
                if item.get("chunk_id") != chunk.get("chunk_id")
            ]
            text = "\n".join([anchor_text, *other_text]).strip()
            if len(text) > EXACT_PAGE_CONTEXT_CHARS:
                text = text[:EXACT_PAGE_CONTEXT_CHARS]
            metadata = {
                str(key): value
                for key, value in chunk.items()
                if isinstance(value, (str, int, float, bool))
            }
            metadata["document_id"] = document
            metadata["page_number"] = page
            metadata["page_end"] = max(
                int(item.get("page_end") or page) for item in siblings
            )
            metadata["chunk_id"] = str(chunk.get("chunk_id") or "")
            title = metadata.get("title") or metadata.get("source_file") or ""
            language = metadata.get("language") or "?"
            results.append(
                {
                    "rank": len(results) + 1,
                    "score": 1.0,
                    "text": text,
                    "citation": (
                        f"{title} ({language}), tr. {page}-{metadata['page_end']}"
                    ),
                    "metadata": metadata,
                    "rerank_score": 10.0,
                }
            )
            if len(results) >= k:
                return results
    return results


def _merge_exact(
    exact: list[dict], ranked: list[dict], k: int
) -> list[dict]:
    """Put high-precision exact-page evidence first and deduplicate pages."""
    if not exact:
        return ranked[:k]
    exact_pages = {_page_identity(item["metadata"]) for item in exact}
    merged = list(exact)
    for item in ranked:
        if _page_identity(item.get("metadata") or {}) in exact_pages:
            continue
        merged.append(item)
    for position, item in enumerate(merged[:k], start=1):
        item["rank"] = position
    return merged[:k]


def hybrid_search(
    query: str,
    k: int = TOP_K,
    *,
    translated_query: str | None = None,
    extra_queries: Sequence[str] = (),
    exact_phrases: Sequence[str] = (),
    branch_weights: dict[str, float] | None = None,
    rerank_query: str | None = None,
    rerank_language_query: str | None = None,
    language: str | None = None,
    doctype: str | None = None,
    topic: str | None = None,
    where: dict[str, Any] | None = None,
    persist_directory: Path = CHROMA_DIR,
    collection_name: str = COLLECTION_NAME,
    diagnostics: dict[str, Any] | None = None,
) -> list[dict]:
    """Fuse dense E5 and BM25 rankings with Reciprocal Rank Fusion."""
    text = (query or "").strip()
    if len(text) < 2 or k <= 0:
        return []
    if not HYBRID_ENABLED:
        results = search(
            text,
            k,
            language=language,
            doctype=doctype,
            topic=topic,
            where=where,
            persist_directory=persist_directory,
            collection_name=collection_name,
        )
        if diagnostics is not None:
            diagnostics.update(
                {
                    "hybrid_enabled": False,
                    "final_top_k": _diagnostic_hits(results),
                }
            )
        return results
    available = collection_count(
        persist_directory=persist_directory,
        collection_name=collection_name,
    )
    if available == 0:
        return []
    where_filter = _build_where(
        language=language,
        doctype=doctype,
        topic=topic,
        where=where,
    )
    candidates = max(k, HYBRID_CANDIDATES)
    translation = (translated_query or "").strip()

    # Deterministic concept expansions are already English canonical phrases;
    # they add lexical+dense recall without another translation call.
    expansions: list[str] = []
    seen_queries = {text.casefold(), translation.casefold()}
    for candidate_query in extra_queries:
        cleaned = (candidate_query or "").strip()
        if len(cleaned) < 2 or cleaned.casefold() in seen_queries:
            continue
        seen_queries.add(cleaned.casefold())
        expansions.append(cleaned)

    weights = {
        "dense_vi": 1.0,
        "dense_en": 1.0,
        "bm25_vi": 1.0,
        "bm25_en": 1.0,
        **{
            f"{branch}_ex_{index}": QUERY_EXPANSION_WEIGHT
            for index in range(1, len(expansions) + 1)
            for branch in ("dense", "bm25")
        },
        **(branch_weights or {}),
    }
    rankings: list[tuple[str, list[dict[str, Any]]]] = []
    rankings.append(
        (
            "dense_vi",
            _dense_hits(
                text, candidates, where_filter, persist_directory, collection_name, available
            ),
        )
    )
    if translation:
        rankings.append(
            (
                "dense_en",
                _dense_hits(
                    translation,
                    candidates,
                    where_filter,
                    persist_directory,
                    collection_name,
                    available,
                ),
            )
        )
    rankings.append(
        (
            "bm25_vi",
            _bm25_hits(text, candidates, where_filter, persist_directory, collection_name),
        )
    )
    if translation:
        rankings.append(
            (
                "bm25_en",
                _bm25_hits(
                    translation, candidates, where_filter, persist_directory, collection_name
                ),
            )
        )
    for index, expanded in enumerate(expansions, start=1):
        rankings.append(
            (
                f"dense_ex_{index}",
                _dense_hits(
                    expanded,
                    candidates,
                    where_filter,
                    persist_directory,
                    collection_name,
                    available,
                ),
            )
        )
        rankings.append(
            (
                f"bm25_ex_{index}",
                _bm25_hits(
                    expanded, candidates, where_filter, persist_directory, collection_name
                ),
            )
        )

    fused_scores: dict[str, float] = {}
    by_id: dict[str, dict[str, Any]] = {}
    contributions: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for branch, ranking in rankings:
        weight = float(weights.get(branch, 1.0))
        if weight <= 0:
            continue
        for position, hit in enumerate(ranking, start=1):
            chunk_id = hit["chunk_id"]
            contribution = weight / (RRF_K + position)
            fused_scores[chunk_id] = fused_scores.get(chunk_id, 0.0) + contribution
            contributions[chunk_id].append(
                {
                    "branch": branch,
                    "rank": position,
                    "branch_score": hit.get("score"),
                    "weight": weight,
                    "rrf_contribution": contribution,
                }
            )
            if chunk_id not in by_id:
                by_id[chunk_id] = hit
    ordered = sorted(fused_scores.items(), key=lambda item: (-item[1], item[0]))
    if diagnostics is not None:
        diagnostics.update(
            {
                "hybrid_enabled": True,
                "branches": {
                    branch: [
                        {
                            "rank": rank,
                            "chunk_id": hit["chunk_id"],
                            "document_id": (
                                hit.get("metadata", {}).get("document_id")
                                or hit.get("metadata", {}).get("doc_id")
                            ),
                            "page_start": hit.get("metadata", {}).get("page_start"),
                            "page_end": hit.get("metadata", {}).get("page_end"),
                            "score": hit.get("score"),
                        }
                        for rank, hit in enumerate(ranking, start=1)
                    ]
                    for branch, ranking in rankings
                },
                "rrf_ranked": [
                    {
                        "rank": rank,
                        "chunk_id": chunk_id,
                        "document_id": (
                            by_id[chunk_id].get("metadata", {}).get("document_id")
                            or by_id[chunk_id].get("metadata", {}).get("doc_id")
                        ),
                        "page_start": by_id[chunk_id].get("metadata", {}).get("page_start"),
                        "page_end": by_id[chunk_id].get("metadata", {}).get("page_end"),
                        "rrf_score": score,
                        "contributions": contributions[chunk_id],
                    }
                    for rank, (chunk_id, score) in enumerate(ordered, start=1)
                ],
            }
        )
    fused = [
        (chunk_id, {**by_id[chunk_id], "score": score})
        for chunk_id, score in ordered
    ]
    results = _to_results(fused, max(k, RERANKER_TOP_N) if RERANK_ENABLED else k)
    if RERANK_ENABLED and results:
        from app.rag.reranker import rerank

        # English chunks are scored against the English query when available:
        # a Vietnamese query against English text is systematically penalised.
        if rerank_language_query:
            english = [hit for hit in results if hit["metadata"].get("language") == "en"]
            other = [hit for hit in results if hit["metadata"].get("language") != "en"]
            ranked_en = rerank(rerank_language_query, english, top_k=len(english)) if english else []
            ranked_other = rerank(rerank_query or text, other, top_k=len(other)) if other else []
            merged = sorted(
                [*ranked_en, *ranked_other],
                key=lambda hit: -hit.get("rerank_score", 0.0),
            )
            for position, hit in enumerate(merged, start=1):
                hit["rank"] = position
                hit["metadata"]["rerank_score"] = hit["rerank_score"]
            exact = _exact_phrase_results(
                exact_phrases, where_filter, k
            )
            final = _merge_exact(exact, merged, k)
            if diagnostics is not None:
                diagnostics["final_top_k"] = _diagnostic_hits(final)
            return final
        reranked = rerank(rerank_query or text, results, top_k=k)
        for hit in reranked:
            hit["metadata"]["rerank_score"] = hit["rerank_score"]
        exact = _exact_phrase_results(exact_phrases, where_filter, k)
        final = _merge_exact(exact, reranked, k)
        if diagnostics is not None:
            diagnostics["final_top_k"] = _diagnostic_hits(final)
        return final
    exact = _exact_phrase_results(exact_phrases, where_filter, k)
    final = _merge_exact(exact, results, k)
    if diagnostics is not None:
        diagnostics["final_top_k"] = _diagnostic_hits(final)
    return final


def _diagnostic_hits(results: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    diagnostic_hits: list[dict[str, Any]] = []
    for item in results:
        metadata = item.get("metadata") or {}
        rerank_score = item.get("rerank_score")
        if rerank_score is None:
            rerank_score = metadata.get("rerank_score")
        diagnostic_hits.append(
            {
                "rank": item.get("rank"),
                "chunk_id": metadata.get("chunk_id"),
                "document_id": (
                    metadata.get("document_id") or metadata.get("doc_id")
                ),
                "page_start": metadata.get("page_start"),
                "page_end": metadata.get("page_end"),
                "rrf_score": item.get("score"),
                "rerank_score": rerank_score,
            }
        )
    return diagnostic_hits
