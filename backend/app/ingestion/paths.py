"""Filesystem layout for the ingestion pipeline.

``data/`` is reserved for PDF source files. The ingestion pipeline still writes
non-PDF captures and derived JSONL/SQLite artifacts to ``artifacts/ingestion_data``
so it cannot violate the PDF-only data policy.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


def repository_root() -> Path:
    return Path(__file__).resolve().parents[3]


@dataclass(frozen=True)
class IngestionPaths:
    root: Path = repository_root()
    data_dir: Path = root / "artifacts" / "ingestion_data"
    raw_dir: Path = data_dir / "raw" / "ingested"
    interim_dir: Path = data_dir / "interim"
    processed_documents_dir: Path = data_dir / "processed" / "documents"
    processed_structured_dir: Path = data_dir / "processed" / "structured"
    manifest_path: Path = data_dir / "manifest.json"
    runtime_manifest_path: Path = data_dir / "manifests" / "health-nutrition-vn.json"
    legacy_food_csv: Path = (
        root
        / "artifacts"
        / "structured_data"
        / "raw"
        / "health-nutrition"
        / "data"
        / "food-composition.csv"
    )

    @classmethod
    def from_root(cls, root: Path) -> "IngestionPaths":
        resolved = root.resolve()
        data_dir = resolved / "artifacts" / "ingestion_data"
        return cls(
            root=resolved,
            data_dir=data_dir,
            raw_dir=data_dir / "raw" / "ingested",
            interim_dir=data_dir / "interim",
            processed_documents_dir=data_dir / "processed" / "documents",
            processed_structured_dir=data_dir / "processed" / "structured",
            manifest_path=data_dir / "manifest.json",
            runtime_manifest_path=data_dir / "manifests" / "health-nutrition-vn.json",
            legacy_food_csv=(
                resolved
                / "artifacts"
                / "structured_data"
                / "raw"
                / "health-nutrition"
                / "data"
                / "food-composition.csv"
            ),
        )

    def ensure_directories(self) -> None:
        for path in (
            self.raw_dir,
            self.interim_dir,
            self.processed_documents_dir,
            self.processed_structured_dir,
            self.manifest_path.parent,
        ):
            path.mkdir(parents=True, exist_ok=True)

    def source_raw_dir(self, source_id: str) -> Path:
        path = self.raw_dir / source_id
        path.mkdir(parents=True, exist_ok=True)
        return path

    def source_interim_dir(self, source_id: str) -> Path:
        path = self.interim_dir / source_id
        path.mkdir(parents=True, exist_ok=True)
        return path
