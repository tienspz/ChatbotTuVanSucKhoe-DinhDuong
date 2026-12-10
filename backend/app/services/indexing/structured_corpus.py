"""Render validated structured tables as citation-ready RAG chunks.

Deterministic structured lookup stays the primary path for numeric questions.
These chunks put the same tables into the vector index so every project dataset
is retrievable through RAG as well, with the source metadata needed for
citations instead of model-generated provenance.
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any

from app.services.bmi.loader import load_bmi_classification_csv
from app.services.bmi.models import BmiClassificationRecord
from app.services.document.manifest import (
    LoadedDatasetManifest,
    ManifestDocument,
    trusted_metadata_from_manifest,
)
from app.services.document.models import DocumentChunk, DocumentMetadata
from app.services.nutrition.loader import load_food_composition_csv
from app.services.nutrition.models import FoodRecord
from app.services.structured.database import FoodDatabaseRepository, FoodItem

USDA_DOCUMENT_ID = "usda-food-composition-subset"
USDA_TITLE = "USDA FoodData Central - 7 thực phẩm bổ sung"
USDA_SOURCE_URL = "https://fdc.nal.usda.gov"
USDA_PUBLISHER = "U.S. Department of Agriculture"
USDA_AUDIENCE = "General public"
USDA_REGION = "Hoa Kỳ"

FOOD_TABLE_TYPE = "food_composition_table"
BMI_TABLE_TYPE = "bmi_classification_table"

NUTRIENT_FIELDS: tuple[tuple[str, str, str], ...] = (
    ("energy_kcal", "Năng lượng", "kcal"),
    ("protein_g", "Đạm", "g"),
    ("carbohydrate_g", "Carbohydrate", "g"),
    ("fat_g", "Chất béo", "g"),
    ("fiber_g", "Chất xơ", "g"),
    ("sugar_g", "Đường", "g"),
    ("sodium_mg", "Natri", "mg"),
    ("calcium_mg", "Canxi", "mg"),
    ("iron_mg", "Sắt", "mg"),
    ("vitamin_c_mg", "Vitamin C", "mg"),
)


@dataclass(frozen=True)
class StructuredCorpus:
    """Chunks and reporting entries produced from the structured tables."""

    chunks: tuple[DocumentChunk, ...]
    sources: tuple[dict[str, str], ...]
    database_included: bool

    @property
    def document_ids(self) -> tuple[str, ...]:
        return tuple(dict.fromkeys(source["document_id"] for source in self.sources))


def build_structured_chunks(
    loaded_manifest: LoadedDatasetManifest,
    *,
    database_path: Path | None = None,
) -> StructuredCorpus:
    """Render every structured record as one self-contained text chunk."""
    food_entry = _single_document(loaded_manifest, FOOD_TABLE_TYPE)
    bmi_entry = _single_document(loaded_manifest, BMI_TABLE_TYPE)

    foods = load_food_composition_csv(
        loaded_manifest.resolve_document_path(food_entry),
        source_document_id=food_entry.document_id,
    )
    bmi_records = load_bmi_classification_csv(
        loaded_manifest.resolve_document_path(bmi_entry),
        source_document_id=bmi_entry.document_id,
    )

    chunks: list[DocumentChunk] = []
    sources: list[dict[str, str]] = []

    food_metadata = _csv_metadata(food_entry, loaded_manifest)
    chunks.extend(_food_chunks(foods, food_entry, food_metadata))
    sources.append(_source_entry(food_entry, "csv-structured"))

    bmi_metadata = _csv_metadata(bmi_entry, loaded_manifest)
    chunks.extend(_bmi_chunks(bmi_records, bmi_entry, bmi_metadata))
    sources.append(_source_entry(bmi_entry, "csv-structured"))

    database_foods = _usda_foods(database_path, exclude_source_id=food_entry.document_id)
    if database_foods:
        usda_metadata = _usda_metadata(database_path)
        chunks.extend(_usda_food_chunks(database_foods, usda_metadata))
        sources.append(
            {
                "document_id": USDA_DOCUMENT_ID,
                "file": str(database_path.name) if database_path else "",
                "file_type": "sqlite",
                "source_group": "sqlite-structured",
            }
        )

    document_ids = [source["document_id"] for source in sources]
    if len(document_ids) != len(set(document_ids)):
        raise ValueError("Structured corpus contains duplicate document_id values")
    chunk_ids = [chunk.chunk_id for chunk in chunks]
    if len(chunk_ids) != len(set(chunk_ids)):
        raise ValueError("Structured corpus contains duplicate chunk_id values")
    return StructuredCorpus(
        chunks=tuple(chunks),
        sources=tuple(sources),
        database_included=bool(database_foods),
    )


def _food_chunks(
    foods: Sequence[FoodRecord],
    entry: ManifestDocument,
    metadata: DocumentMetadata,
) -> list[DocumentChunk]:
    chunks: list[DocumentChunk] = []
    for food in foods:
        values = {
            field: getattr(food, field)
            for field, _, _ in NUTRIENT_FIELDS
        }
        text = _food_text(
            heading="Thực phẩm",
            name=food.food_name,
            code=food.food_code,
            group=food.food_group,
            serving_size_g=food.serving_size_g,
            values=values,
            notes=food.notes,
        )
        chunks.append(
            _chunk(
                document_id=entry.document_id,
                chunk_index=len(chunks),
                key=food.food_code,
                text=text,
                metadata=metadata,
                section=f"food_code={food.food_code}",
            )
        )
    return chunks


def _usda_food_chunks(
    foods: Sequence[FoodItem],
    metadata: DocumentMetadata,
) -> list[DocumentChunk]:
    chunks: list[DocumentChunk] = []
    for food in foods:
        values = {field: getattr(food, field) for field, _, _ in NUTRIENT_FIELDS}
        text = _food_text(
            heading="Food",
            name=food.food_name,
            code=food.food_code,
            group=food.food_group,
            serving_size_g=int(food.serving_size_g),
            values=values,
            notes=food.notes,
        )
        chunks.append(
            _chunk(
                document_id=USDA_DOCUMENT_ID,
                chunk_index=len(chunks),
                key=food.food_code,
                text=text,
                metadata=metadata,
                section=f"food_code={food.food_code}",
            )
        )
    return chunks


def _bmi_chunks(
    records: Sequence[BmiClassificationRecord],
    entry: ManifestDocument,
    metadata: DocumentMetadata,
) -> list[DocumentChunk]:
    chunks: list[DocumentChunk] = []
    for record in records:
        lines = [
            f"Phân loại BMI: {record.category}",
            f"Khoảng BMI: {_range_text(record)}",
            f"Mức nguy cơ: {record.risk_level}",
            f"Lời khuyên: {record.advice}",
            "Áp dụng cho: người trưởng thành châu Á - Thái Bình Dương",
        ]
        chunks.append(
            _chunk(
                document_id=entry.document_id,
                chunk_index=len(chunks),
                key=record.category,
                text="\n".join(lines),
                metadata=metadata,
                section=f"category={record.category}",
            )
        )
    return chunks


def _food_text(
    *,
    heading: str,
    name: str,
    code: str,
    group: str,
    serving_size_g: int,
    values: dict[str, Any],
    notes: str | None,
) -> str:
    lines = [
        f"{heading}: {name} (mã {code})",
        f"Nhóm thực phẩm: {group or 'không có'}",
        f"Khẩu phần chuẩn: {serving_size_g} g",
    ]
    for field, label, unit in NUTRIENT_FIELDS:
        value = values.get(field)
        if value is not None:
            lines.append(f"{label}: {_number(value)} {unit}")
    if notes:
        lines.append(f"Ghi chú: {notes}")
    return "\n".join(lines)


def _range_text(record: BmiClassificationRecord) -> str:
    minimum = _number(record.bmi_min)
    if record.bmi_max is None:
        return f"từ {minimum} trở lên"
    return f"từ {minimum} đến dưới {_number(record.bmi_max)}"


def _chunk(
    *,
    document_id: str,
    chunk_index: int,
    key: str,
    text: str,
    metadata: DocumentMetadata,
    section: str,
) -> DocumentChunk:
    return DocumentChunk(
        chunk_id=_chunk_id(document_id=document_id, key=key, text=text),
        chunk_index=chunk_index,
        text=text,
        metadata=metadata.model_copy(update={"section": section}),
    )


def _chunk_id(*, document_id: str, key: str, text: str) -> str:
    value = f"{document_id}:{key}:{text}".encode("utf-8")
    return hashlib.sha256(value).hexdigest()


def _csv_metadata(
    entry: ManifestDocument,
    loaded_manifest: LoadedDatasetManifest,
) -> DocumentMetadata:
    trusted = trusted_metadata_from_manifest(entry)
    return DocumentMetadata(
        **trusted.model_dump(),
        document_name=Path(entry.file).name,
        source=str(loaded_manifest.resolve_document_path(entry)),
        file_type="csv",
        page_number=None,
    )


def _usda_metadata(
    database_path: Path | None,
) -> DocumentMetadata:
    return DocumentMetadata(
        document_id=USDA_DOCUMENT_ID,
        document_type=FOOD_TABLE_TYPE,
        title=USDA_TITLE,
        source_url=USDA_SOURCE_URL,
        provenance_type="official_web",
        version=None,
        published_date=None,
        effective_date=None,
        status="active",
        issuing_authority=USDA_PUBLISHER,
        publisher=USDA_PUBLISHER,
        audience=USDA_AUDIENCE,
        region=USDA_REGION,
        document_name=database_path.name if database_path else USDA_DOCUMENT_ID,
        source=USDA_SOURCE_URL,
        file_type="sqlite",
        page_number=None,
    )


def _usda_foods(
    database_path: Path | None,
    *,
    exclude_source_id: str,
) -> tuple[FoodItem, ...]:
    if database_path is None or not database_path.is_file():
        return ()
    repository = FoodDatabaseRepository.from_path(database_path)
    try:
        return tuple(
            food
            for food in repository.all_foods()
            if food.source_id.casefold() != exclude_source_id.casefold()
        )
    finally:
        repository.close()


def _source_entry(entry: ManifestDocument, group: str) -> dict[str, str]:
    return {
        "document_id": entry.document_id,
        "file": entry.file,
        "file_type": "csv",
        "source_group": group,
    }


def _single_document(
    loaded_manifest: LoadedDatasetManifest,
    document_type: str,
) -> ManifestDocument:
    matches = [
        entry
        for entry in loaded_manifest.manifest.documents
        if entry.document_type == document_type
    ]
    if len(matches) != 1:
        raise ValueError(
            f"Expected exactly one '{document_type}' manifest entry, got {len(matches)}"
        )
    return matches[0]


def _number(value: Any) -> str:
    decimal_value = Decimal(str(value))
    return format(decimal_value.normalize(), "f")


def count_documents(chunks: Iterable[DocumentChunk]) -> dict[str, int]:
    """Return a deterministic vector count per document for reporting."""
    counts: dict[str, int] = {}
    for chunk in chunks:
        counts[chunk.metadata.document_id] = (
            counts.get(chunk.metadata.document_id, 0) + 1
        )
    return dict(sorted(counts.items()))
