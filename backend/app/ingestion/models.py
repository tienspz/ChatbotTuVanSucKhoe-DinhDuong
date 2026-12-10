"""Typed models shared by the ingestion pipeline and source adapters."""

from __future__ import annotations

from datetime import date, datetime, timezone
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator


class SourceStatus(StrEnum):
    OK = "OK"
    FAILED = "FAILED"
    SKIPPED = "SKIPPED"


class SourceBranch(StrEnum):
    RAG = "RAG"
    DB = "DB"
    EVAL = "EVAL"


class SourcePriority(StrEnum):
    P1 = "P1"
    P2 = "P2"
    P3 = "P3"


class SourceSpec(BaseModel):
    """One authoritative source registered in the ingestion registry."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    source_id: str = Field(min_length=1, pattern=r"^[a-z0-9][a-z0-9_-]*$")
    name: str = Field(min_length=1)
    url_goc: str = Field(min_length=1, pattern=r"^https?://")
    license: str = Field(min_length=1)
    language: str = Field(min_length=2, max_length=8)
    priority: SourcePriority
    branches: tuple[SourceBranch, ...] = Field(min_length=1)
    doc_type: str = Field(default="other", min_length=1)
    audience: str = Field(default="consumer", min_length=1)
    notes: str = ""
    enabled: bool = True

    @field_validator("branches")
    @classmethod
    def unique_branches(cls, value: tuple[SourceBranch, ...]) -> tuple[SourceBranch, ...]:
        if len(set(value)) != len(value):
            raise ValueError("branches must be unique")
        return value


class DocumentSection(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    heading: str | None = None
    text: str = Field(min_length=1)


class ProcessedDocument(BaseModel):
    """Clean document ready for the RAG branch.

    ``sections`` preserve headings so the existing chunker can split by structure.
    ``metadata`` is copied into the generated runtime manifest and kept scalar-only.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    document_id: str = Field(min_length=1)
    source_id: str = Field(min_length=1)
    title: str = Field(min_length=1)
    url: str = Field(min_length=1, pattern=r"^https?://")
    language: str = Field(min_length=2, max_length=8)
    doc_type: str = Field(min_length=1)
    audience: str = Field(min_length=1)
    license: str = Field(min_length=1)
    published_date: str | None = None
    year: int | None = Field(default=None, ge=1900, le=2100)
    sections: tuple[DocumentSection, ...] = Field(min_length=1)
    metadata: dict[str, str | int | float | bool | None] = Field(default_factory=dict)

    @field_validator("published_date")
    @classmethod
    def validate_iso_date(cls, value: str | None) -> str | None:
        if value is None:
            return None
        date.fromisoformat(value)
        return value

    @field_validator("sections")
    @classmethod
    def non_empty_sections(cls, value: tuple[DocumentSection, ...]) -> tuple[DocumentSection, ...]:
        if not any(section.text.strip() for section in value):
            raise ValueError("document must contain usable text")
        return value

    def plain_text(self) -> str:
        """Render sections as Markdown-ish text so the existing TXT loader keeps headings."""
        blocks: list[str] = []
        for section in self.sections:
            if section.heading:
                blocks.append(f"## {section.heading}")
            blocks.append(section.text.strip())
        return "\n\n".join(block for block in blocks if block).strip() + "\n"


class IngestionResult(BaseModel):
    """Outcome of one source adapter; adapters never raise past this boundary."""

    model_config = ConfigDict(extra="forbid")

    source_id: str = Field(min_length=1)
    status: SourceStatus
    notes: str = ""
    error: str | None = None
    documents: tuple[ProcessedDocument, ...] = ()
    records: int = Field(default=0, ge=0)
    urls: tuple[str, ...] = ()
    local_paths: tuple[str, ...] = ()
    http_status: int | None = Field(default=None, ge=100, le=599)
    content_type: str | None = None
    bytes_written: int = Field(default=0, ge=0)
    checksum_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")

    @classmethod
    def failed(cls, source_id: str, error: str, *, notes: str = "") -> "IngestionResult":
        return cls(
            source_id=source_id,
            status=SourceStatus.FAILED,
            error=error[:500],
            notes=notes,
        )

    @classmethod
    def skipped(cls, source_id: str, reason: str) -> "IngestionResult":
        return cls(source_id=source_id, status=SourceStatus.SKIPPED, notes=reason[:500])


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def utc_today() -> str:
    return utc_now().date().isoformat()


def as_scalar_metadata(value: Any) -> str | int | float | bool | None:
    """Coerce metadata to Chroma-friendly scalar values; never store nested objects."""
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return str(value)
