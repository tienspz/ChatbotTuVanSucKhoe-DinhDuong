import logging
from pathlib import Path

from app.core.config import Settings
from app.services.document.chunker import chunk_document
from app.services.document.cleaner import clean_document
from app.services.document.errors import EmptyDocumentError
from app.services.document.loaders import load_document, load_folder
from app.services.document.manifest import (
    LoadedDatasetManifest,
    trusted_metadata_from_manifest,
)
from app.services.document.models import IngestionResult, TrustedDocumentMetadata


logger = logging.getLogger(__name__)


class DocumentIngestionService:
    """Coordinate validation, extraction, cleaning, and chunking."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def ingest(
        self,
        file_path: Path,
        *,
        source: str | None = None,
        document_id: str | None = None,
        trusted_metadata: TrustedDocumentMetadata | None = None,
    ) -> IngestionResult:
        loaded_document = load_document(
            file_path,
            source=source,
            document_id=document_id,
            trusted_metadata=trusted_metadata,
            allowed_extensions=tuple(self._settings.allowed_document_extensions),
            max_size_bytes=self._settings.max_document_size_mb * 1024 * 1024,
        )
        cleaned_document = clean_document(loaded_document)
        chunks = chunk_document(
            cleaned_document,
            chunk_size=self._settings.chunk_size,
            chunk_overlap=self._settings.chunk_overlap,
        )
        if not chunks:
            raise EmptyDocumentError(
                f"No chunks were created from '{cleaned_document.document_name}'."
            )

        logger.info(
            "Document ingestion completed: document_id=%s file_type=%s chunks=%d",
            cleaned_document.document_id,
            cleaned_document.file_type,
            len(chunks),
        )
        return IngestionResult(document=cleaned_document, chunks=chunks)

    def ingest_manifest_document(
        self,
        loaded_manifest: LoadedDatasetManifest,
        document_id: str,
    ) -> IngestionResult:
        """Ingest a document with trusted manifest metadata.

        Manifest semantic and provenance fields take precedence. Technical fields
        such as file name, file type, page number, and section remain parser-derived.
        """
        entry = loaded_manifest.document(document_id)
        return self.ingest(
            loaded_manifest.resolve_document_path(entry),
            trusted_metadata=trusted_metadata_from_manifest(entry),
        )

    def ingest_folder(
        self,
        folder_path: Path,
        *,
        recursive: bool = True,
    ) -> list[IngestionResult]:
        """Nạp và chia đoạn toàn bộ các tài liệu hợp lệ trong một thư mục."""
        folder_result = load_folder(
            folder_path,
            allowed_extensions=tuple(self._settings.allowed_document_extensions),
            recursive=recursive,
            max_size_bytes=self._settings.max_document_size_mb * 1024 * 1024,
        )
        results: list[IngestionResult] = []
        for doc in folder_result.documents:
            cleaned = clean_document(doc)
            chunks = chunk_document(
                cleaned,
                chunk_size=self._settings.chunk_size,
                chunk_overlap=self._settings.chunk_overlap,
            )
            if chunks:
                results.append(IngestionResult(document=cleaned, chunks=chunks))
        logger.info(
            "Folder ingestion completed for '%s': loaded=%d ingested=%d skipped=%d",
            folder_path,
            folder_result.loaded_count,
            len(results),
            folder_result.skipped_count,
        )
        return results
