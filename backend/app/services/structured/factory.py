import json
import logging
from pathlib import Path

from app.services.bmi.loader import load_bmi_classification_csv
from app.services.bmi.service import BmiClassificationService
from app.services.document.manifest import (
    DatasetManifest,
    LoadedDatasetManifest,
    ManifestDocument,
)
from app.services.nutrition.loader import load_food_composition_csv
from app.services.nutrition.service import NutritionLookupService
from app.services.routing.service import DeterministicQueryRouter
from app.services.structured.database import FoodDatabaseRepository
from app.services.structured.query_service import StructuredHealthQueryService
from app.services.structured.source import source_metadata_from_manifest
from app.services.structured.tools import FoodDatabaseTools

logger = logging.getLogger(__name__)


def build_structured_query_service(
    loaded_manifest: LoadedDatasetManifest,
    *,
    database_path: Path | None = None,
) -> StructuredHealthQueryService:
    """Build the local structured branch from CSV files plus an optional SQLite DB."""
    food_entry = _single_document(loaded_manifest, "food_composition_table")
    bmi_entry = _single_document(loaded_manifest, "bmi_classification_table")

    foods = load_food_composition_csv(
        loaded_manifest.resolve_document_path(food_entry),
        source_document_id=food_entry.document_id,
    )
    bmi_records = load_bmi_classification_csv(
        loaded_manifest.resolve_document_path(bmi_entry),
        source_document_id=bmi_entry.document_id,
    )
    nutrition_service = NutritionLookupService(
        foods,
        source=source_metadata_from_manifest(food_entry),
    )
    bmi_service = BmiClassificationService(
        bmi_records,
        source=source_metadata_from_manifest(bmi_entry),
    )
    database_tools = _open_database_tools(database_path)
    food_names = nutrition_service.food_names
    if database_tools is not None:
        food_names = (*food_names, *database_tools.repository.all_names)
    router = DeterministicQueryRouter(food_names=food_names)
    return StructuredHealthQueryService(
        router=router,
        nutrition=nutrition_service,
        bmi=bmi_service,
        database_tools=database_tools,
    )


def build_fallback_structured_query_service(
    *,
    database_path: Path | None = None,
    manifest_path: Path | None = None,
) -> StructuredHealthQueryService:
    """Use structured CSVs when available, with SQLite as an optional food source."""
    nutrition_service = NutritionLookupService(records=(), source=None)
    bmi_service = BmiClassificationService(records=(), source=None)
    if manifest_path is not None:
        try:
            nutrition_service, bmi_service = _build_csv_services(manifest_path)
        except (OSError, ValueError) as exc:
            logger.warning(
                "Structured CSV fallback unavailable (error_type=%s).",
                type(exc).__name__,
            )
    database_tools = _open_database_tools(database_path)
    food_names = nutrition_service.food_names
    if database_tools is not None:
        food_names = (*food_names, *database_tools.repository.all_names)
    router = DeterministicQueryRouter(
        food_names=food_names
    )
    return StructuredHealthQueryService(
        router=router,
        nutrition=nutrition_service,
        bmi=bmi_service,
        database_tools=database_tools,
    )


def _build_csv_services(
    manifest_path: Path,
) -> tuple[NutritionLookupService, BmiClassificationService]:
    resolved_manifest_path = manifest_path.resolve()
    raw_manifest = json.loads(resolved_manifest_path.read_text(encoding="utf-8-sig"))
    manifest = DatasetManifest.model_validate(raw_manifest)
    loaded_manifest = LoadedDatasetManifest(
        manifest=manifest,
        manifest_path=resolved_manifest_path,
        data_root=resolved_manifest_path.parent.parent,
    )
    food_entry = _single_document(loaded_manifest, "food_composition_table")
    bmi_entry = _single_document(loaded_manifest, "bmi_classification_table")
    food_path = loaded_manifest.resolve_document_path(food_entry)
    bmi_path = loaded_manifest.resolve_document_path(bmi_entry)
    if not food_path.is_file() or not bmi_path.is_file():
        raise FileNotFoundError("Structured CSV source files are missing.")

    foods = load_food_composition_csv(
        food_path,
        source_document_id=food_entry.document_id,
    )
    bmi_records = load_bmi_classification_csv(
        bmi_path,
        source_document_id=bmi_entry.document_id,
    )
    return (
        NutritionLookupService(
            foods,
            source=source_metadata_from_manifest(food_entry),
        ),
        BmiClassificationService(
            bmi_records,
            source=source_metadata_from_manifest(bmi_entry),
        ),
    )


def _open_database_tools(database_path: Path | None) -> FoodDatabaseTools | None:
    if database_path is None or not database_path.is_file():
        return None
    try:
        repository = FoodDatabaseRepository.from_path(database_path)
    except Exception:
        return None
    return FoodDatabaseTools(repository)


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
