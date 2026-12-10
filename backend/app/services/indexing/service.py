from collections import OrderedDict
from collections.abc import Sequence

from pydantic import BaseModel, ConfigDict, Field

from app.services.document.models import DocumentChunk
from app.services.embedding.base import EmbeddingService
from app.services.embedding.errors import EmbeddingError
from app.services.vector_store.chroma_store import ChromaVectorStore
from app.services.vector_store.errors import VectorStoreError


class IndexingStatistics(BaseModel):
    """Deterministic summary for one synchronous indexing run."""

    model_config = ConfigDict(frozen=True)

    total_chunks: int = Field(ge=0)
    indexed_chunks: int = Field(ge=0)
    skipped_chunks: int = Field(ge=0)
    failed_chunks: int = Field(ge=0)
    document_ids_processed: tuple[str, ...]
    errors: tuple[str, ...] = ()


class IndexingService:
    """Embed and replace document vectors without background orchestration."""

    def __init__(
        self,
        *,
        embedding_service: EmbeddingService,
        vector_store: ChromaVectorStore,
        embedding_batch_size: int,
    ) -> None:
        if embedding_batch_size <= 0:
            raise ValueError("embedding_batch_size must be greater than zero")
        self._embedding_service = embedding_service
        self._vector_store = vector_store
        self._embedding_batch_size = embedding_batch_size

    def index(self, chunks: Sequence[DocumentChunk]) -> IndexingStatistics:
        total_chunks = len(chunks)
        skipped_chunks = 0
        seen_chunk_ids: set[str] = set()
        grouped: OrderedDict[str, list[DocumentChunk]] = OrderedDict()

        for chunk in chunks:
            if not chunk.text.strip() or chunk.chunk_id in seen_chunk_ids:
                skipped_chunks += 1
                continue
            seen_chunk_ids.add(chunk.chunk_id)
            grouped.setdefault(chunk.metadata.document_id, []).append(chunk)

        indexed_chunks = 0
        failed_chunks = 0
        errors: list[str] = []
        for document_id, document_chunks in grouped.items():
            try:
                embeddings: list[list[float]] = []
                for start in range(0, len(document_chunks), self._embedding_batch_size):
                    batch = document_chunks[start : start + self._embedding_batch_size]
                    embeddings.extend(
                        self._embedding_service.embed_documents(
                            [chunk.text for chunk in batch]
                        )
                    )
                indexed_chunks += self._vector_store.replace_document(
                    document_chunks,
                    embeddings,
                )
            except (EmbeddingError, VectorStoreError, ValueError) as exc:
                failed_chunks += len(document_chunks)
                errors.append(f"{document_id}: {exc}")

        return IndexingStatistics(
            total_chunks=total_chunks,
            indexed_chunks=indexed_chunks,
            skipped_chunks=skipped_chunks,
            failed_chunks=failed_chunks,
            document_ids_processed=tuple(grouped),
            errors=tuple(errors),
        )
