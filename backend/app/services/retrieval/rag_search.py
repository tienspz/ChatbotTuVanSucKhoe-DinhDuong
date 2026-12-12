"""Adapter from the new app.rag.search API to the advisor's result model."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from collections.abc import Callable

from app.rag.config import (
    CHROMA_DIR,
    COLLECTION_NAME,
    QUERY_EXPANSION_ENABLED,
    QUERY_TRANSLATION_ENABLED,
)
from app.rag.search import hybrid_search as rag_hybrid_search
from app.rag.search import search as rag_search
from app.rag.vectorstore import collection_count
from app.services.retrieval.query_expansion import (
    exact_match_phrases,
    expand_retrieval_queries,
)
from langchain_core.documents import Document
from langchain_core.retrievers import BaseRetriever
from langchain_core.tools import tool
from pydantic import Field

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
        translator: Callable[[str], str] | None = None,
    ) -> None:
        if default_top_k <= 0:
            raise ValueError("default_top_k must be greater than zero")
        self._default_top_k = default_top_k
        self._persist_directory = persist_directory
        self._collection_name = collection_name
        self._translator = translator
        self._translation_cache: dict[str, str | None] = {}

    def search(
        self,
        query: str,
        *,
        top_k: int | None = None,
        where: dict[str, object] | None = None,
        branch_weights: dict[str, float] | None = None,
        rerank_query: str | None = None,
        rerank_language_query: str | None = None,
    ) -> tuple[VectorSearchResult, ...]:
        if not query or not query.strip():
            raise VectorStoreError("Search query must not be blank")
        if collection_count(
            persist_directory=self._persist_directory,
            collection_name=self._collection_name,
        ) == 0:
            raise VectorStoreError("The new Chroma collection is empty")
        try:
            translated = self.translate_query(query)
            extras = (
                expand_retrieval_queries(query)[1:]
                if QUERY_EXPANSION_ENABLED
                else ()
            )
            exact_phrases = (
                exact_match_phrases(query)
                if QUERY_EXPANSION_ENABLED
                else ()
            )
            if translated:
                hits = rag_hybrid_search(
                    query,
                    k=self._default_top_k if top_k is None else int(top_k),
                    translated_query=translated,
                    extra_queries=extras,
                    exact_phrases=exact_phrases,
                    branch_weights=branch_weights,
                    rerank_query=rerank_query,
                    rerank_language_query=rerank_language_query,
                    where=where,
                    persist_directory=self._persist_directory,
                    collection_name=self._collection_name,
                )
            else:
                hits = rag_hybrid_search(
                    query,
                    k=self._default_top_k if top_k is None else int(top_k),
                    extra_queries=extras,
                    exact_phrases=exact_phrases,
                    branch_weights=branch_weights,
                    rerank_query=rerank_query,
                    rerank_language_query=rerank_language_query,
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
        """Translate a Vietnamese query to English for the lexical branch.

        Translation failures never break retrieval: the dense branch still runs
        and the caller simply loses the keyword boost.
        """
        if not QUERY_TRANSLATION_ENABLED or self._translator is None:
            return None
        key = query.strip()
        if not key:
            return None
        if key in self._translation_cache:
            return self._translation_cache[key]
        try:
            translated = self._translator(key)
        except Exception:
            translated = None
        translated = (translated or "").strip() or None
        if translated and translated.casefold() == key.casefold():
            translated = None
        self._translation_cache[key] = translated
        return translated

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
        metadata.setdefault(
            "provenance_type", str(metadata.get("provenance_type") or "official_document")
        )
        metadata.setdefault(
            "publisher", str(metadata.get("issuer") or metadata.get("author", ""))
        )
        metadata.setdefault("issuer", str(metadata.get("issuer") or metadata.get("author", "")))
        metadata.setdefault("year", str(metadata.get("year", "")))
        page_start = int(metadata.get("page_start", 1) or 1)
        metadata.setdefault("page_number", page_start)
        metadata.setdefault("page_end", int(metadata.get("page_end", page_start) or page_start))
        metadata.setdefault("rerank_score", float(metadata.get("rerank_score", 0.0) or 0.0))
        score = float(hit.get("score", 0.0))
        distance = max(0.0, 1.0 - score)
        return VectorSearchResult(
            chunk_id=str(metadata.get("chunk_id") or hit.get("citation") or "unknown"),
            text=str(hit.get("text") or ""),
            distance=distance,
            relevance_score=score,
            metadata=metadata,
        )


class KnowledgeBaseRetriever(BaseRetriever):
    """LangChain retriever over the active ``health_nutrition_kb`` collection."""

    # Duck-typed on purpose: tests and future stores only need ``search``.
    search_service: Any = Field(...)
    top_k: int = Field(default=5, ge=1)

    def _get_relevant_documents(
        self, query: str, *, run_manager: Any | None = None
    ) -> list[Document]:
        results = self.search_service.search(query, top_k=self.top_k)
        return [self._to_document(result) for result in results]

    async def _aget_relevant_documents(
        self, query: str, *, run_manager: Any | None = None
    ) -> list[Document]:
        return self._get_relevant_documents(query, run_manager=run_manager)

    @staticmethod
    def _to_document(result: VectorSearchResult) -> Document:
        metadata = {
            "document_id": result.metadata.get("document_id"),
            "title": result.metadata.get("title"),
            "page_start": result.metadata.get("page_number"),
            "page_end": result.metadata.get("page_end"),
            "issuer": result.metadata.get("issuer"),
            "provenance_type": result.metadata.get("provenance_type"),
            "score": result.relevance_score,
        }
        return Document(
            page_content=result.text,
            metadata={key: value for key, value in metadata.items() if value is not None},
        )


@tool
def search_pdf_knowledge(query: str, top_k: int = 5) -> list[Document]:
    """Search the indexed health/nutrition PDFs and return cited evidence chunks."""
    from app.rag.config import TOP_K

    service = RagKnowledgeSearchService(default_top_k=top_k or TOP_K)
    return KnowledgeBaseRetriever(
        search_service=service, top_k=top_k or TOP_K
    ).invoke(query)
