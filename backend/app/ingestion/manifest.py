"""Source-level manifest: provenance, checksums, licenses and honest status."""

from __future__ import annotations

import json
import os
from datetime import date, datetime, timezone
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.ingestion.models import SourceStatus


class SourceManifestEntry(BaseModel):
    """One row of the ingestion source manifest (``artifacts/ingestion_data/manifest.json``)."""

    model_config = ConfigDict(extra="forbid")

    source_id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    url_goc: str = Field(min_length=1)
    url_tai: str | None = None
    ngay_tai: str | None = None
    checksum_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    license: str = Field(min_length=1)
    ngon_ngu: str = Field(min_length=2, max_length=8)
    trang_thai: SourceStatus
    ghi_chu: str = ""
    http_status: int | None = Field(default=None, ge=100, le=599)
    content_type: str | None = None
    bytes: int = Field(default=0, ge=0)
    local_path: str | None = None
    documents: tuple[str, ...] = ()
    records: int = Field(default=0, ge=0)
    priority: str | None = None
    branches: tuple[str, ...] = ()

    @field_validator("ngay_tai")
    @classmethod
    def iso_date(cls, value: str | None) -> str | None:
        if value is not None:
            date.fromisoformat(value)
        return value

    @field_validator("checksum_sha256")
    @classmethod
    def lower_checksum(cls, value: str | None) -> str | None:
        return value.lower() if value else value


class SourceManifestDocument(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: int = 1
    generated_at: str
    sources: tuple[SourceManifestEntry, ...] = ()


class SourceManifestStore:
    """Idempotent manifest store keyed by ``source_id``."""

    def __init__(self, entries: dict[str, SourceManifestEntry] | None = None) -> None:
        self._entries = dict(entries or {})

    @property
    def entries(self) -> tuple[SourceManifestEntry, ...]:
        return tuple(
            sorted(self._entries.values(), key=lambda entry: entry.source_id)
        )

    def get(self, source_id: str) -> SourceManifestEntry | None:
        return self._entries.get(source_id)

    def upsert(self, entry: SourceManifestEntry) -> SourceManifestEntry:
        previous = self._entries.get(entry.source_id)
        if (
            previous is not None
            and previous.trang_thai == SourceStatus.OK
            and entry.trang_thai == SourceStatus.OK
            and previous.checksum_sha256
            and previous.checksum_sha256 == entry.checksum_sha256
            and previous.url_tai == entry.url_tai
        ):
            # A rerun with identical bytes is not a new download.
            entry = entry.model_copy(update={"ngay_tai": previous.ngay_tai})
        self._entries[entry.source_id] = entry
        return entry

    def remove(self, source_id: str) -> None:
        self._entries.pop(source_id, None)

    def to_model(self) -> SourceManifestDocument:
        return SourceManifestDocument(
            generated_at=datetime.now(timezone.utc).isoformat(),
            sources=self.entries,
        )

    def save(self, path: Path) -> None:
        resolved = path.resolve()
        resolved.parent.mkdir(parents=True, exist_ok=True)
        temporary = resolved.with_suffix(resolved.suffix + ".tmp")
        payload = self.to_model().model_dump(mode="json")
        temporary.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        os.replace(temporary, resolved)

    @classmethod
    def load(cls, path: Path) -> "SourceManifestStore":
        resolved = path.resolve()
        if not resolved.is_file():
            return cls()
        try:
            raw = json.loads(resolved.read_text(encoding="utf-8-sig"))
            model = SourceManifestDocument.model_validate(raw)
        except Exception as exc:
            raise ValueError(f"Invalid source manifest '{path}': {exc}") from exc
        return cls({entry.source_id: entry for entry in model.sources})
