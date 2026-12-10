# DEPRECATED (PROMPT_RAG): legacy Chroma adapter for tests/old scripts.
# The chatbot reads artifacts/vector_store/chroma_db through app.rag.search instead.
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import chromadb
from chromadb.api import ClientAPI
from chromadb.api.models.Collection import Collection
from chromadb.config import Settings as ChromaSettings
from chromadb.errors import ChromaError

from app.core.config import Settings
from app.services.document.models import DocumentChunk
from app.services.vector_store.errors import VectorStoreError
from app.services.vector_store.models import MetadataValue, VectorSearchResult


VECTOR_METADATA_FIELDS = (
    "document_id",
    "document_name",
    "title",
    "document_type",
    "source_url",
    "provenance_type",
    "version",
    "published_date",
    "effective_date",
    "status",
    "issuing_authority",
    "publisher",
    "audience",
    "region",
    "page_number",
    "section",
    "file_type",
)
COSINE_DISTANCE_ROUNDOFF_TOLERANCE = 1e-5


class ChromaVectorStore:
    """Persistent local Chroma collection using caller-provided embeddings."""

    def __init__(
        self,
        *,
        persist_directory: Path,
        collection_name: str,
        client: ClientAPI | None = None,
    ) -> None:
        if not collection_name.strip():
            raise ValueError("Chroma collection name must not be blank")
        self._persist_directory = persist_directory.resolve()
        self._collection_name = collection_name
        self._client = client or chromadb.PersistentClient(
            path=str(self._persist_directory),
            settings=ChromaSettings(anonymized_telemetry=False),
        )
        self._collection = self._get_or_create_collection()

    @classmethod
    def from_settings(cls, settings: Settings) -> "ChromaVectorStore":
        if settings.vector_db != "chroma":
            raise ValueError(f"Unsupported vector database: {settings.vector_db}")
        return cls(
            persist_directory=settings.chroma_persist_directory,
            collection_name=settings.chroma_collection_name,
        )

    @property
    def collection_name(self) -> str:
        return self._collection_name

    def count(self) -> int:
        return self._collection.count()

    def replace_document(
        self,
        chunks: Sequence[DocumentChunk],
        embeddings: Sequence[Sequence[float]],
    ) -> int:
        """Upsert current chunks, then remove stale chunks for that document."""
        if not chunks:
            raise ValueError("At least one chunk is required")
        if len(chunks) != len(embeddings):
            raise ValueError("Chunk and embedding counts must match")

        document_ids = {chunk.metadata.document_id for chunk in chunks}
        if len(document_ids) != 1:
            raise ValueError("replace_document accepts chunks from one document")
        document_id = next(iter(document_ids))
        chunk_ids = [chunk.chunk_id for chunk in chunks]
        if len(chunk_ids) != len(set(chunk_ids)):
            raise ValueError("Chunk IDs must be unique within a document")

        try:
            existing = self._collection.get(
                where={"document_id": document_id},
                include=[],
            )
            existing_ids = set(existing["ids"])
            self._collection.upsert(
                ids=chunk_ids,
                embeddings=[list(embedding) for embedding in embeddings],
                documents=[chunk.text for chunk in chunks],
                metadatas=[serialize_chunk_metadata(chunk) for chunk in chunks],
            )
            stale_ids = sorted(existing_ids - set(chunk_ids))
            if stale_ids:
                self._collection.delete(ids=stale_ids)
        except (ChromaError, ValueError) as exc:
            raise VectorStoreError(
                f"Could not replace vectors for document '{document_id}': {exc}"
            ) from exc
        return len(chunks)

    def search(
        self,
        query_embedding: Sequence[float],
        *,
        top_k: int,
        where: dict[str, Any] | None = None,
    ) -> tuple[VectorSearchResult, ...]:
        if not query_embedding:
            raise ValueError("Query embedding must not be empty")
        if top_k <= 0:
            raise ValueError("top_k must be greater than zero")
        available = self.count()
        if available == 0:
            return ()

        query_kwargs: dict[str, Any] = {}
        if where:
            query_kwargs["where"] = where
        try:
            response = self._collection.query(
                query_embeddings=[list(query_embedding)],
                n_results=min(top_k, available),
                include=["documents", "metadatas", "distances"],
                **query_kwargs,
            )
        except (ChromaError, ValueError) as exc:
            raise VectorStoreError(f"Chroma similarity search failed: {exc}") from exc

        ids = (response.get("ids") or [[]])[0]
        documents = (response.get("documents") or [[]])[0]
        metadatas = (response.get("metadatas") or [[]])[0]
        distances = (response.get("distances") or [[]])[0]
        results: list[VectorSearchResult] = []
        for chunk_id, document, metadata, distance in zip(
            ids,
            documents,
            metadatas,
            distances,
            strict=True,
        ):
            normalized_distance = float(distance)
            if (
                -COSINE_DISTANCE_ROUNDOFF_TOLERANCE
                <= normalized_distance
                < 0.0
            ):
                normalized_distance = 0.0
            results.append(
                VectorSearchResult(
                    chunk_id=chunk_id,
                    text=document or "",
                    distance=normalized_distance,
                    relevance_score=1.0 - normalized_distance,
                    metadata=dict(metadata or {}),
                )
            )
        return tuple(results)

    def ids_for_document(self, document_id: str) -> tuple[str, ...]:
        if not document_id.strip():
            raise ValueError("document_id must not be blank")
        try:
            response = self._collection.get(
                where={"document_id": document_id},
                include=[],
            )
        except (ChromaError, ValueError) as exc:
            raise VectorStoreError(
                f"Could not inspect document '{document_id}': {exc}"
            ) from exc
        return tuple(response["ids"])

    def delete_document(self, document_id: str) -> int:
        """Explicitly delete every indexed chunk for one removed document."""
        ids = self.ids_for_document(document_id)
        if ids:
            try:
                self._collection.delete(ids=list(ids))
            except (ChromaError, ValueError) as exc:
                raise VectorStoreError(
                    f"Could not delete document '{document_id}': {exc}"
                ) from exc
        return len(ids)

    def recreate_collection(self, *, confirm: bool = False) -> None:
        """Explicit development-only collection reset with an opt-in guard."""
        if not confirm:
            raise ValueError("Collection recreation requires confirm=True")
        try:
            self._client.delete_collection(self._collection_name)
            self._collection = self._get_or_create_collection()
        except (ChromaError, ValueError) as exc:
            raise VectorStoreError(
                f"Could not recreate collection '{self._collection_name}': {exc}"
            ) from exc

    def _get_or_create_collection(self) -> Collection:
        try:
            return self._client.get_or_create_collection(
                name=self._collection_name,
                configuration={"hnsw": {"space": "cosine"}},
                embedding_function=None,
            )
        except (ChromaError, ValueError) as exc:
            raise VectorStoreError(
                f"Could not open Chroma collection '{self._collection_name}': {exc}"
            ) from exc


def serialize_chunk_metadata(chunk: DocumentChunk) -> dict[str, MetadataValue]:
    """Serialize scalar Chroma metadata while omitting every unknown value."""
    source = chunk.metadata.model_dump()
    metadata: dict[str, MetadataValue] = {
        "chunk_id": chunk.chunk_id,
        "chunk_index": chunk.chunk_index,
    }
    for field in VECTOR_METADATA_FIELDS:
        value: Any = source.get(field)
        if value is not None and isinstance(value, (str, int, float, bool)):
            metadata[field] = value
    return metadata
