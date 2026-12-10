from __future__ import annotations

import concurrent.futures
import csv
import json
from pathlib import Path

import pytest

from app.ingestion.paths import IngestionPaths
from app.services.structured.database import (
    FoodDatabaseError,
    FoodDatabaseRepository,
    FoodNotFoundError,
    UnknownNutrientError,
    rebuild_database,
)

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
        "stt": "1",
        "food_code": "F001",
        "food_name": "Gạo tẻ",
        "food_group": "Ngũ cốc",
        "energy_kcal": "344",
        "protein_g": "7.9",
        "carbohydrate_g": "75.9",
        "fat_g": "1.0",
        "fiber_g": "0.4",
        "sugar_g": "0.1",
        "sodium_mg": "5",
        "calcium_mg": "30",
        "iron_mg": "1.2",
        "vitamin_c_mg": "0",
        "notes": "",
    },
    {
        "stt": "2",
        "food_code": "F002",
        "food_name": "Chuối tiêu",
        "food_group": "Trái cây",
        "energy_kcal": "97",
        "protein_g": "1.5",
        "carbohydrate_g": "22.2",
        "fat_g": "0.3",
        "fiber_g": "0.8",
        "sugar_g": "12.0",
        "sodium_mg": "1",
        "calcium_mg": "8",
        "iron_mg": "0.4",
        "vitamin_c_mg": "8.7",
        "notes": "",
    },
    {
        "stt": "3",
        "food_code": "F003",
        "food_name": "Rau muống",
        "food_group": "Rau củ",
        "energy_kcal": "23",
        "protein_g": "3.2",
        "carbohydrate_g": "3.1",
        "fat_g": "0.4",
        "fiber_g": "2.1",
        "sugar_g": "",
        "sodium_mg": "20",
        "calcium_mg": "100",
        "iron_mg": "1.5",
        "vitamin_c_mg": "25",
        "notes": "",
    },
)

USDA_ROWS = (
    {
        "food_code": "USDA-1",
        "food_name": "Rice, white, cooked",
        "food_group": "Cereal Grains and Pasta",
        "serving_size_g": 100,
        "energy_kcal": 130.0,
        "protein_g": 2.69,
        "fiber_g": 0.4,
        "source_id": "usda_fdc",
        "notes": "per 100 g",
    },
    {
        "food_code": "USDA-1",
        "food_name": "Rice duplicate",
        "food_group": "Cereal Grains and Pasta",
        "serving_size_g": 100,
        "energy_kcal": 100.0,
        "source_id": "usda_fdc",
    },
    {
        "food_name": "Missing code",
        "food_group": "Cereal Grains and Pasta",
        "energy_kcal": 100.0,
    },
)


@pytest.fixture()
def paths(tmp_path: Path) -> IngestionPaths:
    resolved = IngestionPaths.from_root(tmp_path)
    resolved.legacy_food_csv.parent.mkdir(parents=True, exist_ok=True)
    with resolved.legacy_food_csv.open("w", encoding="utf-8", newline="") as target:
        writer = csv.DictWriter(target, fieldnames=HEADER)
        writer.writeheader()
        writer.writerows(ROWS)
    resolved.processed_structured_dir.mkdir(parents=True, exist_ok=True)
    usda_path = resolved.processed_structured_dir / "usda_foods.jsonl"
    usda_path.write_text(
        "\n".join(json.dumps(row, ensure_ascii=False) for row in USDA_ROWS) + "\n",
        encoding="utf-8",
    )
    return resolved


@pytest.fixture()
def repository(paths: IngestionPaths) -> FoodDatabaseRepository:
    report = rebuild_database(paths)
    with FoodDatabaseRepository.from_path(report.database_path) as opened:
        yield opened


def test_rebuild_counts_rows_and_is_idempotent(paths: IngestionPaths) -> None:
    first = rebuild_database(paths)
    second = rebuild_database(paths)

    assert first.foods == 4
    assert first.legacy_rows == 3
    assert first.usda_rows == 1
    assert first.skipped_rows == 2
    assert first.sources == 2
    assert second.foods == first.foods
    assert second.usda_rows == 1
    assert second.database_path.is_file()


def test_lookup_is_accent_insensitive_and_matches_codes(
    repository: FoodDatabaseRepository,
) -> None:
    assert repository.get("gao te").food_code == "F001"
    assert repository.get("GẠO TẺ").food_name == "Gạo tẻ"
    assert repository.get("F002").food_name == "Chuối tiêu"
    assert repository.lookup("chuoi")[0].food_code == "F002"
    assert repository.lookup("rice white")[0].food_code == "USDA-1"
    assert repository.lookup("   ") == ()
    with pytest.raises(FoodNotFoundError):
        repository.get("Thực phẩm không tồn tại")


def test_repository_supports_concurrent_reads(
    repository: FoodDatabaseRepository,
) -> None:
    queries = ["F001", "F002", "F003", "USDA-1"] * 40

    with concurrent.futures.ThreadPoolExecutor(max_workers=16) as executor:
        foods = list(executor.map(repository.get, queries))

    assert [food.food_code for food in foods] == queries


def test_match_names_preserves_order_of_first_mention(
    repository: FoodDatabaseRepository,
) -> None:
    names = repository.match_names("Tôi ăn chuối tiêu cùng gạo tẻ vào buổi sáng")

    assert names == ("Chuối tiêu", "Gạo tẻ")


def test_compare_reports_values_and_direction(
    repository: FoodDatabaseRepository,
) -> None:
    comparison = repository.compare("Gạo tẻ", "Chuối tiêu", "chất xơ")

    assert comparison.unit == "g"
    assert comparison.value_a == pytest.approx(0.4)
    assert comparison.value_b == pytest.approx(0.8)
    assert comparison.difference == pytest.approx(0.4)
    assert comparison.higher == "Chuối tiêu"
    assert comparison.lower == "Gạo tẻ"
    assert comparison.missing == ()


def test_compare_reports_missing_values_without_inventing_numbers(
    repository: FoodDatabaseRepository,
) -> None:
    comparison = repository.compare("Gạo tẻ", "Rau muống", "sugar")

    assert comparison.value_a == pytest.approx(0.1)
    assert comparison.value_b is None
    assert comparison.difference is None
    assert comparison.higher is None
    assert comparison.missing == ("Rau muống",)


def test_compare_rejects_unknown_nutrient(
    repository: FoodDatabaseRepository,
) -> None:
    with pytest.raises(UnknownNutrientError):
        repository.compare("Gạo tẻ", "Chuối tiêu", "vitamin_xyz")


def test_find_rich_orders_and_limits(repository: FoodDatabaseRepository) -> None:
    high = repository.find_rich("fiber", direction="high", limit=2)
    low = repository.find_rich("fiber", direction="low", limit=2)

    assert [item.food_name for item in high] == ["Rau muống", "Chuối tiêu"]
    assert [item.food_name for item in low] == ["Gạo tẻ", "Rice, white, cooked"]
    with pytest.raises(FoodDatabaseError):
        repository.find_rich("fiber", direction="sideways")


def test_sources_are_resolved_from_the_database(
    repository: FoodDatabaseRepository,
) -> None:
    source = repository.source_for("food-composition-table")

    assert source.document_id == "food-composition-table"
    assert source.provenance_type
    with pytest.raises(FoodDatabaseError):
        repository.source_for("missing-source")


def test_database_path_must_exist(tmp_path: Path) -> None:
    with pytest.raises(FoodDatabaseError):
        FoodDatabaseRepository.from_path(tmp_path / "missing.sqlite3")
