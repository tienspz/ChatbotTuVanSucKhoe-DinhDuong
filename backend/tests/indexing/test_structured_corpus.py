from __future__ import annotations

from pathlib import Path

import pytest

from app.services.document.manifest import load_dataset_manifest
from app.services.indexing.structured_corpus import (
    USDA_DOCUMENT_ID,
    build_structured_chunks,
)


PROJECT_ROOT = Path(__file__).resolve().parents[3]
MANIFEST_PATH = (
    PROJECT_ROOT / "artifacts/structured_data/manifests/health-nutrition-vn.json"
)
DATABASE_PATH = (
    PROJECT_ROOT
    / "artifacts/structured_data/processed/structured/health_nutrition.sqlite3"
)
FOOD_CSV = (
    PROJECT_ROOT / "artifacts/structured_data/raw/health-nutrition/data/food-composition.csv"
)
BMI_CSV = (
    PROJECT_ROOT / "artifacts/structured_data/raw/health-nutrition/data/bmi-classification.csv"
)
pytestmark = pytest.mark.skipif(
    not MANIFEST_PATH.is_file(),
    reason="Packaged structured-data corpus was intentionally removed; chatbot uses PDF RAG",
)


def _loaded_manifest():
    return load_dataset_manifest(
        MANIFEST_PATH, data_root=PROJECT_ROOT / "artifacts/structured_data"
    )


def _csv_row_count(path: Path) -> int:
    with path.open(encoding="utf-8-sig") as handle:
        return max(0, sum(1 for line in handle if line.strip()) - 1)


def test_every_structured_row_becomes_one_chunk() -> None:
    expected_chunks = _csv_row_count(FOOD_CSV) + _csv_row_count(BMI_CSV)
    corpus = build_structured_chunks(_loaded_manifest(), database_path=None)

    assert corpus.document_ids == ("food-composition-table", "bmi-classification-table")
    assert len(corpus.chunks) == expected_chunks
    assert corpus.database_included is False


def test_structured_chunks_are_deterministic_and_unique() -> None:
    first = build_structured_chunks(_loaded_manifest(), database_path=DATABASE_PATH)
    second = build_structured_chunks(_loaded_manifest(), database_path=DATABASE_PATH)

    assert [chunk.chunk_id for chunk in first.chunks] == [
        chunk.chunk_id for chunk in second.chunks
    ]
    assert [chunk.text for chunk in first.chunks] == [
        chunk.text for chunk in second.chunks
    ]
    chunk_ids = [chunk.chunk_id for chunk in first.chunks]
    assert len(chunk_ids) == len(set(chunk_ids))


def test_structured_chunks_carry_citation_metadata() -> None:
    corpus = build_structured_chunks(_loaded_manifest(), database_path=DATABASE_PATH)

    for chunk in corpus.chunks:
        assert chunk.metadata.document_id
        assert chunk.metadata.title
        assert chunk.metadata.provenance_type
        assert chunk.text.strip()
    food_chunk = next(
        chunk
        for chunk in corpus.chunks
        if chunk.metadata.document_id == "food-composition-table"
        and "F001" in chunk.text
    )
    assert "344 kcal" in food_chunk.text
    assert food_chunk.metadata.file_type == "csv"
    assert food_chunk.metadata.provenance_type == "unverified"


@pytest.mark.skipif(
    not DATABASE_PATH.is_file(),
    reason="Build the ignored local SQLite database to test USDA rows",
)
def test_usda_rows_are_indexed_from_the_database_with_official_metadata() -> None:
    corpus = build_structured_chunks(_loaded_manifest(), database_path=DATABASE_PATH)

    assert corpus.database_included is True
    assert USDA_DOCUMENT_ID in corpus.document_ids
    usda_chunks = [
        chunk
        for chunk in corpus.chunks
        if chunk.metadata.document_id == USDA_DOCUMENT_ID
    ]
    assert usda_chunks
    for chunk in usda_chunks:
        assert chunk.metadata.source_url == "https://fdc.nal.usda.gov"
        assert chunk.metadata.provenance_type == "official_web"
        assert chunk.metadata.publisher == "U.S. Department of Agriculture"
