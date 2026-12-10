"""Read-only validation for a local health and nutrition dataset manifest."""

import argparse
import sys
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[2]
BACKEND_ROOT = PROJECT_ROOT / "backend"
sys.path.insert(0, str(BACKEND_ROOT))

from app.core.config import Settings  # noqa: E402
from app.services.bmi.loader import (  # noqa: E402
    BmiValidationError,
    load_bmi_classification_csv,
)
from app.services.document.errors import DocumentIngestionError  # noqa: E402
from app.services.document.ingestion_service import DocumentIngestionService  # noqa: E402
from app.services.document.manifest import (  # noqa: E402
    ManifestValidationError,
    load_dataset_manifest,
)
from app.services.nutrition.loader import (  # noqa: E402
    NutritionValidationError,
    load_food_composition_csv,
)


def validate_dataset(manifest_path: Path) -> int:
    """Validate and parse every manifest entry without writing output."""
    try:
        loaded_manifest = load_dataset_manifest(manifest_path)
        service = DocumentIngestionService(Settings(_env_file=None))

        print(
            f"Dataset: {loaded_manifest.manifest.dataset_id} "
            f"({len(loaded_manifest.manifest.documents)} entries)"
        )
        for entry in loaded_manifest.manifest.documents:
            file_path = loaded_manifest.resolve_document_path(entry)
            if entry.document_type == "food_composition_table":
                records = load_food_composition_csv(
                    file_path,
                    source_document_id=entry.document_id,
                )
                print(
                    f"OK food composition {entry.document_id}: "
                    f"records={len(records)} file={entry.file}"
                )
                continue

            if entry.document_type == "bmi_classification_table":
                records = load_bmi_classification_csv(
                    file_path,
                    source_document_id=entry.document_id,
                )
                print(
                    f"OK BMI classification {entry.document_id}: "
                    f"ranges={len(records)} file={entry.file}"
                )
                continue

            result = service.ingest_manifest_document(
                loaded_manifest,
                entry.document_id,
            )
            chunk_lengths = [len(chunk.text) for chunk in result.chunks]
            extracted_characters = sum(
                len(section.text) for section in result.document.sections
            )
            print(
                f"OK document {entry.document_id}: "
                f"sections={len(result.document.sections)} "
                f"characters={extracted_characters} chunks={len(result.chunks)} "
                f"chunk_min={min(chunk_lengths)} chunk_max={max(chunk_lengths)} "
                f"file={entry.file}"
            )
    except (
        BmiValidationError,
        DocumentIngestionError,
        ManifestValidationError,
        NutritionValidationError,
    ) as exc:
        print(f"VALIDATION FAILED: {exc}", file=sys.stderr)
        return 1

    print("VALIDATION PASSED")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Validate a local dataset without embedding or indexing."
    )
    parser.add_argument("manifest", type=Path, help="Path to the dataset manifest")
    arguments = parser.parse_args()
    return validate_dataset(arguments.manifest)


if __name__ == "__main__":
    raise SystemExit(main())
