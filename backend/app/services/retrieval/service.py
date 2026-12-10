# DEPRECATED (PROMPT_RAG): the chatbot now uses app.services.retrieval.rag_search
# backed by app.rag.search and the health_nutrition_kb collection.
from app.services.embedding.base import EmbeddingService
from app.services.embedding.errors import EmptyEmbeddingInputError
from app.services.retrieval.query_expansion import expand_retrieval_queries
from app.services.retrieval.query_translation import QueryTranslator
from app.services.vector_store.chroma_store import ChromaVectorStore
from app.services.vector_store.models import VectorSearchResult


class SimilaritySearchService:
    """Embed one query and return baseline cosine-nearest document chunks."""

    def __init__(
        self,
        *,
        embedding_service: EmbeddingService,
        vector_store: ChromaVectorStore,
        default_top_k: int,
        query_translator: QueryTranslator | None = None,
    ) -> None:
        if default_top_k <= 0:
            raise ValueError("default_top_k must be greater than zero")
        self._embedding_service = embedding_service
        self._vector_store = vector_store
        self._default_top_k = default_top_k
        self._query_translator = query_translator

    def search(
        self,
        query: str,
        *,
        top_k: int | None = None,
        where: dict[str, object] | None = None,
    ) -> tuple[VectorSearchResult, ...]:
        if not query.strip():
            raise EmptyEmbeddingInputError("Search query must not be blank")
        resolved_top_k = self._default_top_k if top_k is None else top_k
        if resolved_top_k <= 0:
            raise ValueError("top_k must be greater than zero")
        queries = list(expand_retrieval_queries(query))
        translated_query = self.translate_query(query)
        if translated_query is not None:
            queries.extend(expand_retrieval_queries(translated_query))
        queries = tuple(dict.fromkeys(queries))
        embeddings = self._embedding_service.embed_documents(queries)
        candidate_limit = min(25, resolved_top_k * 2)
        best_results: dict[str, VectorSearchResult] = {}
        rank_fusion: dict[str, float] = {}
        for embedding in embeddings:
            results = self._vector_store.search(
                embedding, top_k=candidate_limit, where=where
            )
            for rank, result in enumerate(results, start=1):
                rank_fusion[result.chunk_id] = rank_fusion.get(result.chunk_id, 0.0) + 1 / (60 + rank)
                previous = best_results.get(result.chunk_id)
                if previous is None or result.relevance_score > previous.relevance_score:
                    best_results[result.chunk_id] = result
        return tuple(
            sorted(
                best_results.values(),
                key=lambda result: (
                    -rank_fusion[result.chunk_id],
                    -result.relevance_score,
                    result.distance,
                    result.chunk_id,
                ),
            )[:resolved_top_k]
        )

    def translate_query(self, query: str) -> str | None:
        """Return the cached cross-language query, if translation is configured."""
        if self._query_translator is None:
            return None
        return self._query_translator.translate(query)
