"""DEPRECATED (PROMPT_RAG): legacy PDF pipeline using pypdf.

The chatbot now uses ``app.rag`` (PyMuPDF + E5 + ChromaDB).  This module is
kept for reference/tests only; do not wire it back into chat.
"""

"""Orchestrate PDF extraction, chunking, embedding and similarity search."""

from collections.abc import Callable
from pathlib import Path

from app.services.embedding.base import EmbeddingService
from app.services.pdf_rag.chunker import chunk_pages
from app.services.pdf_rag.cleaner import clean_text
from app.services.pdf_rag.discovery import discover_pdfs
from app.services.pdf_rag.errors import PdfRagError
from app.services.pdf_rag.extractor import extract_pdf
from app.services.pdf_rag.models import BuildReport, PdfChunk, SearchHit
from app.services.pdf_rag.store import PdfChromaStore


ProgressCallback = Callable[[str], None]


class PdfRagPipeline:
    """A self-contained, PDF-only retrieval pipeline.

    No CSV, TXT, HTML or JSONL path is read: the corpus is discovered from
    ``*.pdf`` below ``pdf_root``, and every derived artifact lives in the
    Chroma persistence directory.
    """

    def __init__(
        self,
        *,
        pdf_root: Path,
        persist_directory: Path,
        collection_name: str,
        embedding_service: EmbeddingService,
        chunk_size: int = 800,
        chunk_overlap: int = 100,
        embedding_batch_size: int = 8,
    ) -> None:
        if chunk_size <= 0:
            raise ValueError("chunk_size must be greater than zero")
        if chunk_overlap < 0 or chunk_overlap >= chunk_size:
            raise ValueError("chunk_overlap must be non-negative and smaller than chunk_size")
        if embedding_batch_size <= 0:
            raise ValueError("embedding_batch_size must be greater than zero")
        self._pdf_root = pdf_root.resolve()
        self._embedding_service = embedding_service
        self._chunk_size = chunk_size
        self._chunk_overlap = chunk_overlap
        self._embedding_batch_size = embedding_batch_size
        self._store = PdfChromaStore(
            persist_directory=persist_directory,
            collection_name=collection_name,
        )

    @property
    def collection_name(self) -> str:
        return self._store.collection_name

    @property
    def embedding_model(self) -> str:
        return self._embedding_service.model_name

    def count(self) -> int:
        return self._store.count()

    def build(
        self,
        *,
        reset: bool = False,
        progress: ProgressCallback | None = None,
    ) -> BuildReport:
        """Index every canonical PDF below the configured root.

        The operation is idempotent: chunk IDs are content-derived and upserts
        replace stale chunks for each document.
        """
        if reset:
            self._store.recreate()

        pdf_paths = discover_pdfs(self._pdf_root)
        if not pdf_paths:
            raise PdfRagError(f"No PDF files found below: {self._pdf_root}")

        _notify(progress, f"Found {len(pdf_paths)} canonical PDF file(s).")
        documents_indexed = 0
        chunks_indexed = 0
        skipped_documents = 0
        errors: list[str] = []
        seen_sha256: set[str] = set()

        for position, pdf_path in enumerate(pdf_paths, start=1):
            relative_path = pdf_path.relative_to(self._pdf_root).as_posix()
            try:
                document = extract_pdf(pdf_path, source_path=relative_path)
                if document.sha256 in seen_sha256:
                    skipped_documents += 1
                    _notify(progress, f"[{position}/{len(pdf_paths)}] skip duplicate {relative_path}")
                    continue
                seen_sha256.add(document.sha256)

                chunks = chunk_pages(
                    document.pages,
                    document_id=document.document_id,
                    source_path=relative_path,
                    title=document.title,
                    chunk_size=self._chunk_size,
                    chunk_overlap=self._chunk_overlap,
                )
                embeddings = self._embed_chunks(chunks)
                self._store.upsert_chunks(chunks, embeddings)
            except PdfRagError as exc:
                errors.append(f"{relative_path}: {exc}")
                _notify(progress, f"[{position}/{len(pdf_paths)}] FAILED {relative_path}: {exc}")
                continue

            documents_indexed += 1
            chunks_indexed += len(chunks)
            _notify(
                progress,
                f"[{position}/{len(pdf_paths)}] indexed {relative_path} "
                f"({document.page_count} pages, {len(chunks)} chunks)",
            )

        report = BuildReport(
            pdf_files_found=len(pdf_paths),
            documents_indexed=documents_indexed,
            chunks_indexed=chunks_indexed,
            skipped_documents=skipped_documents,
            errors=tuple(errors),
            collection_name=self.collection_name,
            total_vectors=self._store.count(),
        )
        if report.documents_indexed == 0:
            raise PdfRagError(
                "No PDF could be indexed. Errors: " + "; ".join(report.errors)
            )
        return report

    def ask(self, question: str, *, top_k: int = 5) -> tuple[SearchHit, ...]:
        """Embed a question and return the most similar PDF chunks."""
        normalized_question = clean_text(question)
        if not normalized_question:
            raise ValueError("question must not be blank")
        if top_k <= 0:
            raise ValueError("top_k must be greater than zero")
        query_embedding = self._embedding_service.embed_query(normalized_question)
        return self._store.search(query_embedding, top_k=top_k)

    def _embed_chunks(self, chunks: tuple[PdfChunk, ...]) -> list[list[float]]:
        embeddings: list[list[float]] = []
        for start in range(0, len(chunks), self._embedding_batch_size):
            batch = chunks[start : start + self._embedding_batch_size]
            embeddings.extend(
                self._embedding_service.embed_documents([chunk.text for chunk in batch])
            )
        return embeddings


def _notify(progress: ProgressCallback | None, message: str) -> None:
    if progress is not None:
        progress(message)
