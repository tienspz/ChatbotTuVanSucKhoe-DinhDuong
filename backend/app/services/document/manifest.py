import json
import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path, PurePosixPath
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from app.services.document.hashing import compute_file_sha256
from app.services.document.models import TrustedDocumentMetadata


SHA256_PATTERN = re.compile(r"^[0-9a-f]{64}$")

DocumentType = Literal[
    "nutrition_guideline",
    "health_guideline",
    "food_composition_table",
    "bmi_classification_table",
    "food_safety_guideline",
    "physical_activity_guideline",
    "other",
]
ProvenanceType = Literal[
    "official_document",
    "official_web",
    "derived_from_official_document",
    "derived_from_official_web",
    "unverified",
]
DocumentStatus = Literal[
    "active",
    "inactive",
    "superseded",
    "unknown",
    "active_for_region",
]


class ManifestValidationError(ValueError):
    """Raised when a dataset manifest or referenced file is invalid."""


class ManifestScope(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    publisher: str = Field(min_length=1)
    publisher_en: str | None = None
    audience: str = Field(min_length=1)
    region: str = Field(min_length=1)
    language: str = Field(min_length=2)


class DatasetProvenance(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    description: str = Field(min_length=1)
    maintainer: str = Field(min_length=1)
    primary_source_type: str = Field(min_length=1)
    verification_status: str = Field(min_length=1)


class ProvenanceMetadata(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    provenance_type: ProvenanceType
    source_url: str | None = None
    source_domain: str = Field(min_length=1)
    verified_source: bool
    original_official_document_available: bool


class ApplicabilityMetadata(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    publisher: str = Field(min_length=1)
    audience: str | None = None
    region: str | None = None


class StructuredDataMetadata(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    format: Literal["csv"]
    primary_key: str = Field(min_length=1)
    contains_energy: bool
    contains_macronutrients: bool
    contains_micronutrients: bool
    contains_bmi_ranges: bool


class ManifestDocument(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    file: str = Field(min_length=1)
    document_id: str = Field(min_length=1)
    title: str = Field(min_length=1)
    document_type: DocumentType
    provenance: ProvenanceMetadata
    version: str | None = None
    published_date: str | None = None
    effective_date: str | None = None
    status: DocumentStatus
    issuing_authority: str = Field(min_length=1)
    applicability: ApplicabilityMetadata
    sha256: str | None = None
    structured_data: StructuredDataMetadata | None = None
    notes: str | None = None

    @field_validator("file")
    @classmethod
    def validate_relative_file_path(cls, value: str) -> str:
        normalized = PurePosixPath(value.replace("\\", "/"))
        if normalized.is_absolute() or ".." in normalized.parts:
            raise ValueError("file must be a safe path relative to the data directory")
        return normalized.as_posix()

    @field_validator("sha256")
    @classmethod
    def validate_sha256(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.lower()
        if not SHA256_PATTERN.fullmatch(normalized):
            raise ValueError("sha256 must contain exactly 64 hexadecimal characters")
        return normalized

    @field_validator("published_date", "effective_date")
    @classmethod
    def validate_iso_date(cls, value: str | None) -> str | None:
        if value is not None:
            try:
                date.fromisoformat(value)
            except ValueError as exc:
                raise ValueError("date must use ISO format YYYY-MM-DD") from exc
        return value


class DatasetManifest(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    schema_version: Literal[1]
    dataset_id: str = Field(min_length=1)
    dataset_name: str = Field(min_length=1)
    scope: ManifestScope
    dataset_provenance: DatasetProvenance | None = None
    documents: tuple[ManifestDocument, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_unique_documents(self) -> "DatasetManifest":
        document_ids = [item.document_id.casefold() for item in self.documents]
        if len(document_ids) != len(set(document_ids)):
            raise ValueError("duplicate document_id values are not allowed")

        file_references = [item.file.casefold() for item in self.documents]
        if len(file_references) != len(set(file_references)):
            raise ValueError("duplicate file references are not allowed")
        return self


@dataclass(frozen=True)
class LoadedDatasetManifest:
    manifest: DatasetManifest
    manifest_path: Path
    data_root: Path

    def resolve_document_path(self, entry: ManifestDocument) -> Path:
        candidate = (self.data_root / Path(*PurePosixPath(entry.file).parts)).resolve()
        try:
            candidate.relative_to(self.data_root)
        except ValueError as exc:
            raise ManifestValidationError(
                f"Manifest file escapes the data directory: {entry.file}"
            ) from exc
        return candidate

    def document(self, document_id: str) -> ManifestDocument:
        for entry in self.manifest.documents:
            if entry.document_id == document_id:
                return entry
        raise ManifestValidationError(f"Unknown document_id: {document_id}")


def load_dataset_manifest(
    manifest_path: Path,
    *,
    data_root: Path | None = None,
) -> LoadedDatasetManifest:
    """Load a manifest and validate all local file references and checksums."""
    resolved_manifest_path = manifest_path.resolve()
    if not resolved_manifest_path.is_file():
        raise ManifestValidationError(f"Manifest does not exist: {manifest_path}")

    try:
        raw_data = json.loads(resolved_manifest_path.read_text(encoding="utf-8-sig"))
        manifest = DatasetManifest.model_validate(raw_data)
    except (OSError, json.JSONDecodeError, ValidationError) as exc:
        raise ManifestValidationError(f"Invalid manifest '{manifest_path}': {exc}") from exc

    resolved_data_root = (
        data_root.resolve()
        if data_root is not None
        else resolved_manifest_path.parent.parent.resolve()
    )
    loaded = LoadedDatasetManifest(
        manifest=manifest,
        manifest_path=resolved_manifest_path,
        data_root=resolved_data_root,
    )
    _validate_referenced_files(loaded)
    return loaded


def _validate_referenced_files(loaded: LoadedDatasetManifest) -> None:
    for entry in loaded.manifest.documents:
        file_path = loaded.resolve_document_path(entry)
        if not file_path.is_file():
            raise ManifestValidationError(
                f"Referenced file does not exist for '{entry.document_id}': {entry.file}"
            )
        if entry.sha256 is not None:
            actual_sha256 = compute_file_sha256(file_path)
            if actual_sha256 != entry.sha256:
                raise ManifestValidationError(
                    f"SHA-256 mismatch for '{entry.document_id}': "
                    f"expected {entry.sha256}, got {actual_sha256}"
                )


def trusted_metadata_from_manifest(
    entry: ManifestDocument,
) -> TrustedDocumentMetadata:
    """Map trusted semantic metadata without inventing absent values."""
    return TrustedDocumentMetadata(
        document_id=entry.document_id,
        document_type=entry.document_type,
        title=entry.title,
        source_url=entry.provenance.source_url,
        provenance_type=entry.provenance.provenance_type,
        version=entry.version,
        published_date=entry.published_date,
        effective_date=entry.effective_date,
        status=entry.status,
        issuing_authority=entry.issuing_authority,
        publisher=entry.applicability.publisher,
        audience=entry.applicability.audience,
        region=entry.applicability.region,
    )
