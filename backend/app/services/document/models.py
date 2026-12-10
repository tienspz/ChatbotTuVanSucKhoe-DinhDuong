from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


FileType = Literal["pdf", "docx", "txt", "csv", "sqlite"]


class TrustedDocumentMetadata(BaseModel):
    """Semantic and provenance metadata supplied by a trusted manifest."""

    model_config = ConfigDict(frozen=True)

    document_id: str
    document_type: str | None = None
    title: str | None = None
    source_url: str | None = None
    provenance_type: str | None = None
    version: str | None = None
    published_date: str | None = None
    effective_date: str | None = None
    status: str | None = None
    issuing_authority: str | None = None
    publisher: str | None = None
    audience: str | None = None
    region: str | None = None


class DocumentMetadata(TrustedDocumentMetadata):
    """Metadata shared by one extracted section and its chunks."""

    document_name: str
    source: str | None = None
    file_type: FileType
    page_number: int | None = Field(default=None, ge=1)
    section: str | None = None


class DocumentSection(BaseModel):
    """A logical unit extracted from a source document."""

    model_config = ConfigDict(frozen=True)

    text: str
    metadata: DocumentMetadata


class LoadedDocument(TrustedDocumentMetadata):
    """A parsed document before or after cleaning."""

    document_name: str
    source: str | None = None
    file_type: FileType
    sections: tuple[DocumentSection, ...]


class DocumentChunk(BaseModel):
    """A clean text chunk ready to be passed to an embedding provider."""

    model_config = ConfigDict(frozen=True)

    chunk_id: str
    chunk_index: int = Field(ge=0)
    text: str
    metadata: DocumentMetadata


class IngestionResult(BaseModel):
    """Output of the Phase 2 document ingestion pipeline."""

    model_config = ConfigDict(frozen=True)

    document: LoadedDocument
    chunks: tuple[DocumentChunk, ...]


class FolderLoadingResult(BaseModel):
    """Output when scanning and loading a folder of documents."""

    model_config = ConfigDict(frozen=True)

    folder_path: str
    documents: tuple[LoadedDocument, ...]
    total_files_scanned: int
    loaded_count: int
    skipped_count: int
    skipped_details: tuple[tuple[str, str], ...] = ()
