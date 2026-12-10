"""Persist PDF chunks and query them with ChromaDB cosine similarity."""

from collections.abc import Sequence
from pathlib import Path

import chromadb
from chromadb.api import ClientAPI
from chromadb.api.models.Collection import Collection
from chromadb.config import Settings as ChromaSettings
from chromadb.errors import ChromaError

from app.services.pdf_rag.errors import PdfRagError
from app.services.pdf_rag.models import PdfChunk, SearchHit


class PdfChromaStore:
    """Local persistent Chroma collection for PDF chunks."""

    def __init__(
        self,
        *,
        persist_directory: Path,
        collection_name: str,
        client: ClientAPI | None = None,
    ) -> None:
        if not collection_name.strip():
            raise ValueError("collection_name must not be blank")
        self._persist_directory = persist_directory.resolve()
        self._collection_name = collection_name
        self._client = client or chromadb.PersistentClient(
            path=str(self._persist_directory),
            settings=ChromaSettings(anonymized_telemetry=False),
        )
        self._collection = self._get_or_create_collection()

    @property
    def collection_name(self) -> str:
        return self._collection_name

    def count(self) -> int:
        return self._collection.count()

    def recreate(self) -> None:
        """Delete and recreate the collection (explicit rebuild only)."""
        try:
            self._client.delete_collection(self._collection_name)
        except (ChromaError, ValueError):
            pass
        self._collection = self._get_or_create_collection()

    def upsert_chunks(
        self,
        chunks: Sequence[PdfChunk],
        embeddings: Sequence[Sequence[float]],
    ) -> int:
        """Upsert a document's chunks and delete stale chunks for that document."""
        if not chunks:
            raise ValueError("At least one chunk is required")
        if len(chunks) != len(embeddings):
            raise ValueError("Chunk and embedding counts must match")
        if any(not chunk.text.strip() for chunk in chunks):
            raise ValueError("Chunk text must not be blank")

        document_ids = {chunk.document_id for chunk in chunks}
        if len(document_ids) != 1:
            raise ValueError("upsert_chunks accepts chunks from one document")
        chunk_ids = [chunk.chunk_id for chunk in chunks]
        if len(chunk_ids) != len(set(chunk_ids)):
            raise ValueError("Chunk IDs must be unique within a document")

        document_id = next(iter(document_ids))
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
                metadatas=[_serialize_metadata(chunk) for chunk in chunks],
            )
            stale_ids = sorted(existing_ids - set(chunk_ids))
            if stale_ids:
                self._collection.delete(ids=stale_ids)
        except (ChromaError, ValueError) as exc:
            raise PdfRagError(
                f"Could not upsert PDF chunks for '{document_id}': {exc}"
            ) from exc
        return len(chunks)

    def search(
        self,
        query_embedding: Sequence[float],
        *,
        top_k: int = 5,
    ) -> tuple[SearchHit, ...]:
        """Return the chunks closest to the query vector by cosine distance."""
        if not query_embedding:
            raise ValueError("query_embedding must not be empty")
        if top_k <= 0:
            raise ValueError("top_k must be greater than zero")
        available = self.count()
        if available == 0:
            return ()

        try:
            response = self._collection.query(
                query_embeddings=[list(query_embedding)],
                n_results=min(top_k, available),
                include=["documents", "metadatas", "distances"],
            )
        except (ChromaError, ValueError) as exc:
            raise PdfRagError(f"Chroma similarity search failed: {exc}") from exc

        ids = (response.get("ids") or [[]])[0]
        documents = (response.get("documents") or [[]])[0]
        metadatas = (response.get("metadatas") or [[]])[0]
        distances = (response.get("distances") or [[]])[0]
        hits: list[SearchHit] = []
        for chunk_id, document, metadata, distance in zip(
            ids,
            documents,
            metadatas,
            distances,
            strict=True,
        ):
            normalized_distance = max(0.0, float(distance))
            hits.append(
                SearchHit(
                    chunk_id=chunk_id,
                    text=document or "",
                    distance=normalized_distance,
                    score=1.0 - normalized_distance,
                    metadata=dict(metadata or {}),
                )
            )
        return tuple(hits)

    def _get_or_create_collection(self) -> Collection:
        try:
            return self._client.get_or_create_collection(
                name=self._collection_name,
                configuration={"hnsw": {"space": "cosine"}},
                embedding_function=None,
            )
        except (ChromaError, ValueError) as exc:
            raise PdfRagError(
                f"Could not open Chroma collection '{self._collection_name}': {exc}"
            ) from exc


def _serialize_metadata(chunk: PdfChunk) -> dict[str, str | int]:
    return {
        "chunk_id": chunk.chunk_id,
        "document_id": chunk.document_id,
        "source_path": chunk.source_path,
        "title": chunk.title,
        "chunk_index": chunk.chunk_index,
        "page_start": chunk.page_start,
        "page_end": chunk.page_end,
        "character_count": len(chunk.text),
    }
