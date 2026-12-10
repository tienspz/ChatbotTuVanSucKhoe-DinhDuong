"""Adapter from the new app.rag.search API to the advisor's result model."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from app.rag.config import CHROMA_DIR, COLLECTION_NAME
from app.rag.search import search as rag_search
from app.rag.vectorstore import collection_count
from app.services.vector_store.errors import VectorStoreError
from app.services.vector_store.models import VectorSearchResult


class RagKnowledgeSearchService:
    """Duck-typed replacement for SimilaritySearchService using the new store."""

    def __init__(
        self,
        *,
        default_top_k: int,
        persist_directory: Path = CHROMA_DIR,
        collection_name: str = COLLECTION_NAME,
    ) -> None:
        if default_top_k <= 0:
            raise ValueError("default_top_k must be greater than zero")
        self._default_top_k = default_top_k
        self._persist_directory = persist_directory
        self._collection_name = collection_name

    def search(
        self,
        query: str,
        *,
        top_k: int | None = None,
        where: dict[str, object] | None = None,
    ) -> tuple[VectorSearchResult, ...]:
        if not query or not query.strip():
            raise VectorStoreError("Search query must not be blank")
        if collection_count(
            persist_directory=self._persist_directory,
            collection_name=self._collection_name,
        ) == 0:
            raise VectorStoreError("The new Chroma collection is empty")
        try:
            hits = rag_search(
                query,
                k=self._default_top_k if top_k is None else int(top_k),
                where=where,
                persist_directory=self._persist_directory,
                collection_name=self._collection_name,
            )
        except Exception as exc:
            raise VectorStoreError(
                f"New knowledge-base search failed: {type(exc).__name__}"
            ) from exc
        return tuple(self._to_result(hit) for hit in hits)

    def translate_query(self, query: str) -> str | None:
        # E5 is multilingual; no extra translation call is needed.
        return None

    @staticmethod
    def _to_result(hit: dict[str, Any]) -> VectorSearchResult:
        metadata = {
            str(key): value
            for key, value in dict(hit.get("metadata") or {}).items()
            if isinstance(value, (str, int, float, bool))
        }
        metadata.setdefault("document_id", str(metadata.get("doc_id", "")))
        metadata.setdefault("document_name", str(metadata.get("source_file", "")))
        metadata.setdefault("title", str(metadata.get("title", "")))
        metadata.setdefault("source_url", str(metadata.get("source_url", "")))
        metadata.setdefault("provenance_type", "pdf_source")
        metadata.setdefault("publisher", str(metadata.get("author", "")))
        metadata.setdefault("page_number", int(metadata.get("page_start", 1) or 1))
        score = float(hit.get("score", 0.0))
        distance = max(0.0, 1.0 - score)
        return VectorSearchResult(
            chunk_id=str(metadata.get("chunk_id") or hit.get("citation") or "unknown"),
            text=str(hit.get("text") or ""),
            distance=distance,
            relevance_score=score,
            metadata=metadata,
        )
