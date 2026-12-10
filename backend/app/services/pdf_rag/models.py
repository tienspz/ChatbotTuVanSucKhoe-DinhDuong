"""Core value objects for the PDF-only RAG pipeline."""

from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class PdfPage(BaseModel):
    """Text extracted from one physical PDF page."""

    model_config = ConfigDict(frozen=True)

    page_number: int = Field(ge=1)
    text: str


class PdfDocument(BaseModel):
    """A PDF whose pages were extracted and validated."""

    model_config = ConfigDict(frozen=True)

    document_id: str
    source_path: str
    title: str
    sha256: str
    page_count: int = Field(ge=1)
    pages: tuple[PdfPage, ...]


class PdfChunk(BaseModel):
    """A cleaned text chunk with its source page range."""

    model_config = ConfigDict(frozen=True)

    chunk_id: str
    document_id: str
    source_path: str
    title: str
    chunk_index: int = Field(ge=0)
    page_start: int = Field(ge=1)
    page_end: int = Field(ge=1)
    text: str


class SearchHit(BaseModel):
    """One similarity-search result returned by ChromaDB."""

    model_config = ConfigDict(frozen=True)

    chunk_id: str
    text: str
    distance: float
    score: float
    metadata: dict[str, Any]


class BuildReport(BaseModel):
    """Summary of one PDF indexing run."""

    model_config = ConfigDict(frozen=True)

    pdf_files_found: int = Field(ge=0)
    documents_indexed: int = Field(ge=0)
    chunks_indexed: int = Field(ge=0)
    skipped_documents: int = Field(ge=0)
    errors: tuple[str, ...] = ()
    collection_name: str
    total_vectors: int = Field(ge=0)
