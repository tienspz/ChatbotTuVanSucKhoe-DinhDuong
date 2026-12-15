"""Adapter from the new app.rag.search API to the advisor's result model."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from collections.abc import Callable, Iterable

from app.rag.config import (
    CHROMA_DIR,
    COLLECTION_NAME,
    EMBED_MODEL,
    HYBRID_ENABLED,
    QUERY_EXPANSION_ENABLED,
    QUERY_EXPANSION_WEIGHT,
    QUERY_TRANSLATION_ENABLED,
    RERANK_ENABLED,
    RERANKER_MODEL,
    RERANKER_SCORE_THRESHOLD,
    RRF_K,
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

from app.services.advisor.errors import AdvisorError, AdvisorRateLimitError
from app.services.structured.normalization import normalize_lookup_text
from app.services.vector_store.errors import VectorStoreError
from app.services.vector_store.models import VectorSearchResult


NAMED_SOURCE_CANDIDATE_K = 20
SOURCE_ALIASES: tuple[tuple[str, ...], ...] = (
    ("who", "world health organization", "to chuc y te the gioi"),
    ("efsa", "european food safety authority"),
    ("fao", "food and agriculture organization"),
    ("nih", "medlineplus", "national institutes of health"),
    ("usda", "dietary guidelines for americans"),
    ("cdc", "centers for disease control"),
    ("nhs",),
    ("bo y te", "ministry of health"),
)
_SOURCE_METADATA_FIELDS = (
    "title",
    "issuer",
    "publisher",
    "source_file",
    "document_name",
    "source_url",
)


def _normalized_words(value: str) -> str:
    return f" {normalize_lookup_text(value)} "


def mentioned_sources(query: str) -> tuple[tuple[str, ...], ...]:
    """Return publisher aliases the user explicitly names in the question."""
    normalized = _normalized_words(query)
    return tuple(
        aliases
        for aliases in SOURCE_ALIASES
        if any(_normalized_words(alias) in normalized for alias in aliases)
    )


def texts_match_sources(
    texts: Iterable[str | None], sources: tuple[tuple[str, ...], ...]
) -> bool:
    if not sources:
        return False
    combined = " ".join(_normalized_words(str(text or "")) for text in texts)
    return any(
        _normalized_words(alias) in combined
        for aliases in sources
        for alias in aliases
    )


def _prioritize_mentioned_sources(
    query: str, hits: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Keep evidence from a publisher named in the question when it exists.

    If the named publisher is absent, keep the original hits so the advisor
    gate can run its wider search. When it is present, remove other publishers
    so an explicit "according to EFSA" question cannot cite FAO/WHO instead.
    """
    sources = mentioned_sources(query)
    if not sources or len(hits) <= 1:
        return hits
    indexed = list(enumerate(hits))

    def matches(hit: dict[str, Any]) -> bool:
        metadata = dict(hit.get("metadata") or {})
        texts = [str(metadata.get(field) or "") for field in _SOURCE_METADATA_FIELDS]
        return texts_match_sources(texts, sources)

    matched = [hit for _, hit in indexed if matches(hit)]
    if not matched:
        return hits
    return matched


class QueryTranslationFailedError(AdvisorError):
    """Raised when an evaluation requires translation but it did not complete."""


class RagKnowledgeSearchService:
    """Duck-typed replacement for SimilaritySearchService using the new store."""

    def __init__(
        self,
        *,
        default_top_k: int,
        persist_directory: Path = CHROMA_DIR,
        collection_name: str = COLLECTION_NAME,
        translator: Callable[[str], str] | None = None,
        diagnostics_enabled: bool = False,
        fail_on_translation_error: bool = False,
    ) -> None:
        if default_top_k <= 0:
            raise ValueError("default_top_k must be greater than zero")
        self._default_top_k = default_top_k
        self._persist_directory = persist_directory
        self._collection_name = collection_name
        self._translator = translator
        self._translation_cache: dict[str, str | None] = {}
        self._translation_errors: dict[str, str | None] = {}
        self._translation_rate_limits: dict[str, bool] = {}
        self._diagnostics_enabled = diagnostics_enabled
        self._fail_on_translation_error = fail_on_translation_error
        self.last_diagnostics: dict[str, Any] | None = None
        self.last_translation_error_type: str | None = None
        self.last_translation_rate_limited = False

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
        requested_k = self._default_top_k if top_k is None else int(top_k)
        mentioned = mentioned_sources(query)
        candidate_k = (
            max(requested_k, NAMED_SOURCE_CANDIDATE_K) if mentioned else requested_k
        )
        try:
            self.last_diagnostics = None
            translated = self.translate_query(query)
            if self._fail_on_translation_error and self.last_translation_error_type:
                if self._diagnostics_enabled:
                    self.last_diagnostics = self._translation_failure_diagnostics(
                        query
                    )
                raise QueryTranslationFailedError(
                    self.last_translation_error_type
                )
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
            diagnostics: dict[str, Any] | None = None
            if self._diagnostics_enabled:
                diagnostics = {
                    "query": query,
                    "translated_query": translated,
                    "translation_error_type": self.last_translation_error_type,
                    "translation_rate_limited": self.last_translation_rate_limited,
                    "expansion_queries": list(extras),
                    "exact_phrases": list(
                        exact_match_phrases(query)
                        if QUERY_EXPANSION_ENABLED
                        else ()
                    ),
                    "configuration": {
                        "query_translation_enabled": QUERY_TRANSLATION_ENABLED,
                        "translator_available": self._translator is not None,
                        "query_translation_model": self._translation_model_name(),
                        "query_translation_prompt_version": self._translation_prompt_version(),
                        "query_expansion_enabled": QUERY_EXPANSION_ENABLED,
                        "query_expansion_weight": QUERY_EXPANSION_WEIGHT,
                        "hybrid_enabled": HYBRID_ENABLED,
                        "reranker_enabled": RERANK_ENABLED,
                        "reranker_model": RERANKER_MODEL,
                        "reranker_score_threshold": RERANKER_SCORE_THRESHOLD,
                        "embedding_model": EMBED_MODEL,
                        "collection_name": self._collection_name,
                        "rrf_k": RRF_K,
                    },
                }
            if translated:
                hits = rag_hybrid_search(
                    query,
                    k=candidate_k,
                    translated_query=translated,
                    extra_queries=extras,
                    exact_phrases=exact_phrases,
                    branch_weights=branch_weights,
                    rerank_query=rerank_query,
                    rerank_language_query=rerank_language_query,
                    where=where,
                    persist_directory=self._persist_directory,
                    collection_name=self._collection_name,
                    **({"diagnostics": diagnostics} if diagnostics is not None else {}),
                )
            else:
                hits = rag_hybrid_search(
                    query,
                    k=candidate_k,
                    extra_queries=extras,
                    exact_phrases=exact_phrases,
                    branch_weights=branch_weights,
                    rerank_query=rerank_query,
                    rerank_language_query=rerank_language_query,
                    where=where,
                    persist_directory=self._persist_directory,
                    collection_name=self._collection_name,
                    **({"diagnostics": diagnostics} if diagnostics is not None else {}),
                )
            hits = _prioritize_mentioned_sources(query, hits)[:requested_k]
            if diagnostics is not None:
                final_entries = diagnostics.get("final_top_k")
                if isinstance(final_entries, list):
                    by_chunk = {
                        entry.get("chunk_id"): entry
                        for entry in final_entries
                        if isinstance(entry, dict)
                    }
                    ordered_entries = []
                    used: set[object] = set()
                    for hit in hits:
                        chunk_id = (hit.get("metadata") or {}).get("chunk_id")
                        if chunk_id in by_chunk and chunk_id not in used:
                            ordered_entries.append(by_chunk[chunk_id])
                            used.add(chunk_id)
                    if len(ordered_entries) == len(hits):
                        diagnostics["final_top_k"] = ordered_entries
                self.last_diagnostics = diagnostics
        except QueryTranslationFailedError:
            raise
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
        self.last_translation_error_type = None
        self.last_translation_rate_limited = False
        if not QUERY_TRANSLATION_ENABLED:
            return None
        if self._translator is None:
            self.last_translation_error_type = "TranslatorUnavailable"
            return None
        key = query.strip()
        if not key:
            return None
        if key in self._translation_cache:
            self.last_translation_error_type = self._translation_errors.get(key)
            self.last_translation_rate_limited = self._translation_rate_limits.get(
                key, False
            )
            return self._translation_cache[key]
        try:
            translated = self._translator(key)
        except Exception as exc:
            translated = None
            self.last_translation_error_type = type(exc).__name__
            self.last_translation_rate_limited = (
                isinstance(exc, AdvisorRateLimitError)
                or getattr(exc, "status_code", None) == 429
                or getattr(exc, "code", None) == 429
                or "429" in str(exc)
            )
        translated = (translated or "").strip() or None
        if translated and translated.casefold() == key.casefold():
            translated = None
        if translated is None and self.last_translation_error_type is None:
            self.last_translation_error_type = "EmptyTranslation"
        self._translation_cache[key] = translated
        self._translation_errors[key] = self.last_translation_error_type
        self._translation_rate_limits[key] = self.last_translation_rate_limited
        return translated

    def _translation_failure_diagnostics(self, query: str) -> dict[str, Any]:
        return {
            "query": query,
            "translated_query": None,
            "translation_error_type": self.last_translation_error_type,
            "translation_rate_limited": self.last_translation_rate_limited,
            "configuration": {
                "query_translation_enabled": QUERY_TRANSLATION_ENABLED,
                "translator_available": self._translator is not None,
                "query_translation_model": self._translation_model_name(),
                "query_translation_prompt_version": self._translation_prompt_version(),
                "reranker_enabled": RERANK_ENABLED,
                "embedding_model": EMBED_MODEL,
                "collection_name": self._collection_name,
                "reranker_score_threshold": RERANKER_SCORE_THRESHOLD,
                "rrf_k": RRF_K,
            },
        }

    def _translation_model_name(self) -> str | None:
        translator = getattr(self._translator, "__self__", None)
        name = getattr(translator, "model_name", None)
        return str(name) if name else None

    def _translation_prompt_version(self) -> str | None:
        translator = getattr(self._translator, "__self__", None)
        version = getattr(translator, "prompt_version", None)
        return str(version) if version else None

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
