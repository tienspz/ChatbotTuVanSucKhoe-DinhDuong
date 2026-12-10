from __future__ import annotations

import csv
import shutil
from pathlib import Path

import pytest

from app.ingestion.paths import IngestionPaths
from app.services.bmi.service import BmiClassificationService
from app.services.nutrition.service import NutritionLookupService
from app.services.routing.models import QueryRoute
from app.services.routing.service import DeterministicQueryRouter
from app.services.structured.database import FoodDatabaseRepository, rebuild_database
from app.services.structured.factory import (
    build_fallback_structured_query_service,
)
from app.services.structured.query_service import StructuredHealthQueryService
from app.services.structured.tools import FoodDatabaseTools


HEADER = (
    "stt",
    "food_code",
    "food_name",
    "food_group",
    "energy_kcal",
    "protein_g",
    "carbohydrate_g",
    "fat_g",
    "fiber_g",
    "sugar_g",
    "sodium_mg",
    "calcium_mg",
    "iron_mg",
    "vitamin_c_mg",
    "notes",
)

ROWS = (
    {
        "stt": "1", "food_code": "F001", "food_name": "Gạo tẻ", "food_group": "Ngũ cốc",
        "energy_kcal": "344", "protein_g": "7.9", "carbohydrate_g": "75.9",
        "fat_g": "1.0", "fiber_g": "1.0", "sugar_g": "0.1", "sodium_mg": "2",
        "calcium_mg": "30", "iron_mg": "1.4", "vitamin_c_mg": "0", "notes": "",
    },
    {
        "stt": "2", "food_code": "F002", "food_name": "Chuối tiêu", "food_group": "Trái cây",
        "energy_kcal": "89", "protein_g": "1.1", "carbohydrate_g": "22.8",
        "fat_g": "0.3", "fiber_g": "2.6", "sugar_g": "12.2", "sodium_mg": "1",
        "calcium_mg": "6", "iron_mg": "0.3", "vitamin_c_mg": "8.7", "notes": "",
    },
    {
        "stt": "3", "food_code": "F003", "food_name": "Rau muống", "food_group": "Rau củ",
        "energy_kcal": "23", "protein_g": "3.2", "carbohydrate_g": "3.1",
        "fat_g": "0.4", "fiber_g": "2.1", "sugar_g": "", "sodium_mg": "20",
        "calcium_mg": "100", "iron_mg": "1.5", "vitamin_c_mg": "25", "notes": "",
    },
    {
        "stt": "4", "food_code": "F004", "food_name": "Cơm trắng", "food_group": "Ngũ cốc",
        "energy_kcal": "130", "protein_g": "2.7", "carbohydrate_g": "28.2",
        "fat_g": "0.3", "fiber_g": "0.4", "sugar_g": "0.1", "sodium_mg": "1",
        "calcium_mg": "10", "iron_mg": "0.2", "vitamin_c_mg": "0", "notes": "",
    },
)


@pytest.fixture()
def service(tmp_path: Path) -> StructuredHealthQueryService:
    paths = IngestionPaths.from_root(tmp_path)
    paths.legacy_food_csv.parent.mkdir(parents=True, exist_ok=True)
    with paths.legacy_food_csv.open("w", encoding="utf-8", newline="") as target:
        writer = csv.DictWriter(target, fieldnames=HEADER)
        writer.writeheader()
        writer.writerows(ROWS)
    paths.processed_structured_dir.mkdir(parents=True, exist_ok=True)
    report = rebuild_database(paths)
    repository = FoodDatabaseRepository.from_path(report.database_path)
    tools = FoodDatabaseTools(repository)
    yield StructuredHealthQueryService(
        router=DeterministicQueryRouter(food_names=repository.all_names),
        nutrition=NutritionLookupService((), source=None),
        bmi=BmiClassificationService((), source=None),
        database_tools=tools,
    )
    repository.close()


def test_database_lookup_returns_structured_tool_payload(
    service: StructuredHealthQueryService,
) -> None:
    result = service.query("100 g cơm trắng có bao nhiêu kcal?")

    assert result.route == QueryRoute.STRUCTURED_NUTRITION
    assert result.tool_used is True
    assert result.data is not None
    assert result.data["kind"] == "food_lookup"
    assert result.data["food_name"] == "Cơm trắng"
    assert result.data["nutrients"]["energy_kcal"] == pytest.approx(130.0)
    assert result.sources[0].document_id == "food-composition-table"


def test_database_lookup_scales_to_requested_serving(
    service: StructuredHealthQueryService,
) -> None:
    result = service.query("150 g gạo tẻ có bao nhiêu kcal?")

    assert result.data is not None
    assert result.data["serving_size_g"] == pytest.approx(150.0)
    assert result.data["nutrients"]["energy_kcal"] == pytest.approx(516.0)


def test_database_comparison_uses_two_foods(
    service: StructuredHealthQueryService,
) -> None:
    result = service.query("So sánh calo giữa gạo tẻ và chuối tiêu")

    assert result.tool_used is True
    assert result.data is not None
    assert result.data["kind"] == "comparison"
    assert result.data["value_a"] == pytest.approx(344.0)
    assert result.data["value_b"] == pytest.approx(89.0)
    assert result.data["higher"] == "Gạo tẻ"
    assert len(result.sources) == 1


def test_database_ranked_search_orders_foods(
    service: StructuredHealthQueryService,
) -> None:
    result = service.query("Thực phẩm nào giàu canxi nhất?")

    assert result.tool_used is True
    assert result.data is not None
    assert result.data["kind"] == "ranked_foods"
    assert result.data["nutrient"] == "calcium"
    assert result.data["foods"][0]["food_name"] == "Rau muống"


def test_database_unknown_food_returns_no_data_without_fabrication(
    service: StructuredHealthQueryService,
) -> None:
    result = service.query("100 g món không tồn tại có bao nhiêu kcal?")

    assert result.route in {QueryRoute.UNKNOWN, QueryRoute.STRUCTURED_NUTRITION}
    assert result.data is None
    assert result.sources == ()
    assert result.tool_used is False


def test_database_contextual_follow_up_uses_history(
    service: StructuredHealthQueryService,
) -> None:
    result = service.query(
        "Thực phẩm này có bao nhiêu kcal?",
        history=({"role": "user", "content": "Cơm trắng có bao nhiêu kcal?"},),
    )

    assert result.data is not None
    assert result.data["food_name"] == "Cơm trắng"


def test_fallback_service_can_use_the_database(tmp_path: Path) -> None:
    paths = IngestionPaths.from_root(tmp_path)
    paths.legacy_food_csv.parent.mkdir(parents=True, exist_ok=True)
    with paths.legacy_food_csv.open("w", encoding="utf-8", newline="") as target:
        writer = csv.DictWriter(target, fieldnames=HEADER)
        writer.writeheader()
        writer.writerows(ROWS)
    paths.processed_structured_dir.mkdir(parents=True, exist_ok=True)
    report = rebuild_database(paths)

    service = build_fallback_structured_query_service(database_path=report.database_path)
    result = service.query("100 g cơm trắng có bao nhiêu kcal?")

    assert result.data is not None
    assert result.data["food_name"] == "Cơm trắng"
    assert result.tool_used is True


@pytest.mark.skipif(
    not Path("artifacts/structured_data/manifests/health-nutrition-vn.json").is_file(),
    reason="Packaged structured-data corpus was intentionally removed; chatbot uses PDF RAG",
)
def test_fallback_service_uses_structured_csvs_when_other_manifest_files_are_missing(
    tmp_path: Path,
) -> None:
    source_root = Path("artifacts/structured_data")
    manifest_path = tmp_path / "artifacts/structured_data/manifests/health-nutrition-vn.json"
    csv_directory = tmp_path / "artifacts/structured_data/raw/health-nutrition/data"
    manifest_path.parent.mkdir(parents=True)
    csv_directory.mkdir(parents=True)
    shutil.copyfile(
        source_root / "manifests/health-nutrition-vn.json",
        manifest_path,
    )
    for filename in ("food-composition.csv", "bmi-classification.csv"):
        shutil.copyfile(
            source_root / "raw/health-nutrition/data" / filename,
            csv_directory / filename,
        )

    service = build_fallback_structured_query_service(
        manifest_path=manifest_path,
    )

    bmi = service.query("Tôi nặng 65 kg và cao 170 cm. BMI của tôi là bao nhiêu?")
    food = service.query("100 g gạo tẻ có bao nhiêu kcal?")

    assert bmi.route == QueryRoute.STRUCTURED_BMI
    assert bmi.data is not None
    assert bmi.data["bmi"] == "22.5"
    assert bmi.sources[0].document_id == "bmi-classification-table"
    assert food.route == QueryRoute.STRUCTURED_NUTRITION
    assert food.data is not None
    assert food.data["food_name"] == "Gạo tẻ"
    assert food.sources[0].document_id == "food-composition-table"
