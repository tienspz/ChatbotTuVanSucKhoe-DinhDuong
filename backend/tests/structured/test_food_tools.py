from __future__ import annotations

import csv
import json
from pathlib import Path

import pytest

from app.ingestion.paths import IngestionPaths
from app.services.structured.database import FoodDatabaseRepository, rebuild_database
from app.services.structured.tools import (
    TOOL_COMPARE,
    TOOL_LOOKUP,
    TOOL_RICH,
    FoodDatabaseTools,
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


@pytest.fixture()
def tools(tmp_path: Path) -> FoodDatabaseTools:
    paths = IngestionPaths.from_root(tmp_path)
    paths.legacy_food_csv.parent.mkdir(parents=True, exist_ok=True)
    with paths.legacy_food_csv.open("w", encoding="utf-8", newline="") as target:
        writer = csv.DictWriter(target, fieldnames=HEADER)
        writer.writeheader()
        writer.writerows(ROWS)
    paths.processed_structured_dir.mkdir(parents=True, exist_ok=True)
    (paths.processed_structured_dir / "usda_foods.jsonl").write_text(
        json.dumps(
            {
                "food_code": "USDA-1",
                "food_name": "Rice, white, cooked",
                "food_group": "Cereal Grains and Pasta",
                "energy_kcal": 130.0,
                "fiber_g": 0.4,
                "source_id": "usda_fdc",
            }
        )
        + "\n",
        encoding="utf-8",
    )
    report = rebuild_database(paths)
    repository = FoodDatabaseRepository.from_path(report.database_path)
    yield FoodDatabaseTools(repository)
    repository.close()


def test_lookup_scales_nutrients_to_the_serving(tools: FoodDatabaseTools) -> None:
    outcome = tools.lookup_food("Gạo tẻ", 150)

    assert outcome.tool == TOOL_LOOKUP
    assert outcome.ok
    assert outcome.data["serving_size_g"] == 150
    assert outcome.data["nutrients"]["energy_kcal"] == pytest.approx(516.0)
    assert outcome.data["nutrients"]["protein_g"] == pytest.approx(11.85)
    assert "516 kcal" in outcome.content
    assert "150 g" in outcome.content
    assert len(outcome.sources) == 1


def test_lookup_reports_food_not_found_without_numbers(
    tools: FoodDatabaseTools,
) -> None:
    outcome = tools.lookup_food("Món không tồn tại")

    assert not outcome.ok
    assert outcome.error
    assert outcome.sources == ()
    assert outcome.data["kind"] == "error"


def test_compare_returns_units_and_source(tools: FoodDatabaseTools) -> None:
    outcome = tools.compare_foods("Gạo tẻ", "Chuối tiêu", "chất xơ")

    assert outcome.tool == TOOL_COMPARE
    assert outcome.ok
    assert outcome.data["unit"] == "g"
    assert outcome.data["value_a"] == pytest.approx(0.4)
    assert outcome.data["value_b"] == pytest.approx(0.8)
    assert outcome.data["higher"] == "Chuối tiêu"
    assert "0.4 g" in outcome.content
    assert "0.8 g" in outcome.content
    assert len(outcome.sources) == 1


def test_compare_reports_missing_data(tools: FoodDatabaseTools) -> None:
    outcome = tools.compare_foods("Gạo tẻ", "Rau muống", "sugar")

    assert outcome.ok
    assert outcome.data["missing"] == ["Rau muống"]
    assert "Thiếu số liệu" in outcome.content
    assert "không thể so sánh đầy đủ" in outcome.content


def test_compare_rejects_unknown_nutrient(tools: FoodDatabaseTools) -> None:
    outcome = tools.compare_foods("Gạo tẻ", "Chuối tiêu", "vitamin_zzz")

    assert not outcome.ok
    assert outcome.error


def test_find_foods_rich_in_ranks_with_units(tools: FoodDatabaseTools) -> None:
    outcome = tools.find_foods_rich_in("vitamin_c", direction="high", limit=2)

    assert outcome.tool == TOOL_RICH
    assert outcome.ok
    assert [row["food_name"] for row in outcome.data["foods"]] == [
        "Rau muống",
        "Chuối tiêu",
    ]
    assert outcome.data["foods"][0]["value"] == pytest.approx(25.0)
    assert outcome.data["foods"][0]["unit"] == "mg"
    assert "Rau muống" in outcome.content


def test_find_foods_rich_in_can_return_lowest(tools: FoodDatabaseTools) -> None:
    outcome = tools.find_foods_rich_in("sodium", direction="low", limit=2)

    assert outcome.ok
    assert outcome.data["foods"][0]["food_name"] == "Chuối tiêu"


def test_langchain_tools_are_wired_with_structured_schemas(
    tools: FoodDatabaseTools,
) -> None:
    bundled = {tool.name: tool for tool in tools.as_langchain_tools()}

    assert set(bundled) == {TOOL_LOOKUP, TOOL_COMPARE, TOOL_RICH}
    assert bundled[TOOL_LOOKUP].args_schema.__name__ == "FoodLookupInput"

    content = bundled[TOOL_LOOKUP].invoke(
        {"food": "Gạo tẻ", "serving_size_g": 100}
    )
    assert isinstance(content, str)
    assert "344 kcal" in content
    assert "Gạo tẻ" in content
