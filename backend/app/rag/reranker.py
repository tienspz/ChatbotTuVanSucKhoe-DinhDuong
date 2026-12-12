"""Multilingual cross-encoder reranking for the fused candidate list."""

from __future__ import annotations

from functools import lru_cache
from typing import Any

from app.rag.config import RERANKER_MODEL


@lru_cache(maxsize=2)
def _load_cross_encoder(model_name: str):
    from sentence_transformers import CrossEncoder

    return CrossEncoder(model_name)


def rerank_scores(query: str, texts: list[str], *, model_name: str = RERANKER_MODEL) -> list[float]:
    """Score ``(query, passage)`` pairs; returns one float per passage."""
    if not texts:
        return []
    from app.rag.runtime_lock import RAG_NATIVE_LOCK

    with RAG_NATIVE_LOCK:
        model = _load_cross_encoder(model_name)
        pairs = [(query, text) for text in texts]
        scores = model.predict(pairs, show_progress_bar=False)
    return [float(score) for score in scores]


def rerank(
    query: str,
    hits: list[dict[str, Any]],
    *,
    top_k: int,
    model_name: str = RERANKER_MODEL,
) -> list[dict[str, Any]]:
    """Re-order candidate chunks by cross-encoder relevance, keeping metadata."""
    candidates = hits[: max(top_k, len(hits))]
    if not candidates:
        return []
    texts = [str(hit.get("text") or "") for hit in candidates]
    scores = rerank_scores(query, texts, model_name=model_name)
    ranked = sorted(
        zip(candidates, scores, strict=False),
        key=lambda item: (-item[1], item[0].get("rank", 0)),
    )
    results: list[dict[str, Any]] = []
    for position, (hit, score) in enumerate(ranked[:top_k], start=1):
        results.append(
            {
                **hit,
                "rank": position,
                "rerank_score": round(float(score), 6),
            }
        )
    return results
