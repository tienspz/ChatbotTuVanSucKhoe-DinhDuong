import csv
from decimal import Decimal
from pathlib import Path

import pytest

from app.services.nutrition.loader import (
    REQUIRED_COLUMNS,
    NutritionValidationError,
    load_food_composition_csv,
)
from app.services.nutrition.service import NutritionLookupService
from app.services.structured.models import StructuredSourceMetadata


BASE_ROW = {
    "stt": "1",
    "food_code": "F001",
    "food_name": "Gạo tẻ",
    "food_group": "Ngũ cốc",
    "energy_kcal": "344",
    "protein_g": "7.9",
    "carbohydrate_g": "75.9",
    "fat_g": "1.0",
    "fiber_g": "1.0",
    "sugar_g": "0.1",
    "sodium_mg": "2",
    "calcium_mg": "30",
    "iron_mg": "1.4",
    "vitamin_c_mg": "0",
    "notes": "",
}


def _write_csv(
    path: Path,
    rows: list[dict[str, str]],
    *,
    fieldnames: list[str] | None = None,
    encoding: str = "utf-8",
) -> None:
    selected_fields = fieldnames or list(REQUIRED_COLUMNS)
    with path.open("w", encoding=encoding, newline="") as target:
        writer = csv.DictWriter(target, fieldnames=selected_fields)
        writer.writeheader()
        writer.writerows(rows)


def _load(path: Path):
    return load_food_composition_csv(
        path,
        source_document_id="food-composition-table",
    )


def _source() -> StructuredSourceMetadata:
    return StructuredSourceMetadata(
        document_id="food-composition-table",
        title="Bảng thành phần dinh dưỡng",
        provenance_type="unverified",
        publisher="Tài liệu tham khảo nội bộ",
        audience="Người trưởng thành",
        region="Việt Nam",
    )


def test_valid_csv_loads_typed_food_record(tmp_path: Path) -> None:
    path = tmp_path / "food.csv"
    _write_csv(path, [BASE_ROW])

    records = _load(path)

    assert len(records) == 1
    record = records[0]
    assert record.food_code == "F001"
    assert record.food_name == "Gạo tẻ"
    assert record.serving_size_g == 100
    assert record.energy_kcal == 344
    assert record.protein_g == Decimal("7.9")
    assert record.source_document_id == "food-composition-table"


def test_blank_micronutrient_stays_none_not_zero(tmp_path: Path) -> None:
    path = tmp_path / "food.csv"
    _write_csv(path, [{**BASE_ROW, "iron_mg": "", "vitamin_c_mg": ""}])

    record = _load(path)[0]

    assert record.iron_mg is None
    assert record.vitamin_c_mg is None


def test_decimal_comma_is_accepted(tmp_path: Path) -> None:
    path = tmp_path / "food.csv"
    _write_csv(path, [{**BASE_ROW, "protein_g": "7,9"}])

    assert _load(path)[0].protein_g == Decimal("7.9")


def test_missing_required_column_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "food.csv"
    fields = [column for column in REQUIRED_COLUMNS if column != "food_code"]
    row = {key: value for key, value in BASE_ROW.items() if key in fields}
    _write_csv(path, [row], fieldnames=fields)

    with pytest.raises(NutritionValidationError, match="food_code"):
        _load(path)


def test_duplicate_food_code_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "food.csv"
    _write_csv(path, [BASE_ROW, {**BASE_ROW, "stt": "2", "food_name": "Gạo nếp"}])

    with pytest.raises(NutritionValidationError, match="Duplicate food_code"):
        _load(path)


def test_duplicate_normalized_food_name_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "food.csv"
    _write_csv(
        path,
        [
            BASE_ROW,
            {
                **BASE_ROW,
                "stt": "2",
                "food_code": "F002",
                "food_name": "GAO TE",
            },
        ],
    )

    with pytest.raises(NutritionValidationError, match="Duplicate food_name"):
        _load(path)


def test_negative_or_unparseable_nutrient_is_rejected(tmp_path: Path) -> None:
    negative_path = tmp_path / "negative.csv"
    _write_csv(negative_path, [{**BASE_ROW, "energy_kcal": "-1"}])
    with pytest.raises(NutritionValidationError, match="energy_kcal"):
        _load(negative_path)

    invalid_path = tmp_path / "invalid.csv"
    _write_csv(invalid_path, [{**BASE_ROW, "protein_g": "bảy"}])
    with pytest.raises(NutritionValidationError, match="protein_g"):
        _load(invalid_path)


def test_empty_csv_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "food.csv"
    _write_csv(path, [])

    with pytest.raises(NutritionValidationError, match="empty"):
        _load(path)


def test_lookup_is_case_and_accent_insensitive(tmp_path: Path) -> None:
    path = tmp_path / "food.csv"
    _write_csv(path, [BASE_ROW])
    service = NutritionLookupService(_load(path), source=_source())

    by_code = service.find_by_code("f001")
    by_name = service.find_by_name("GAO TE")

    assert by_code is not None and by_code.food.food_name == "Gạo tẻ"
    assert by_name is not None and by_name.food.food_code == "F001"
    assert by_name.source is not None
    assert by_name.source.document_id == "food-composition-table"


def test_find_in_query_prefers_code_then_longest_name(tmp_path: Path) -> None:
    path = tmp_path / "food.csv"
    _write_csv(
        path,
        [
            BASE_ROW,
            {
                **BASE_ROW,
                "stt": "2",
                "food_code": "F016",
                "food_name": "Chuối tiêu",
                "food_group": "Trái cây",
            },
            {
                **BASE_ROW,
                "stt": "3",
                "food_code": "F017",
                "food_name": "Chuối",
                "food_group": "Trái cây",
            },
        ],
    )
    service = NutritionLookupService(_load(path), source=_source())

    by_code = service.find_in_query("F016 có bao nhiêu kcal?")
    by_name = service.find_in_query("100 g chuối tiêu cung cấp bao nhiêu năng lượng?")

    assert by_code is not None and by_code.food.food_code == "F016"
    assert by_name is not None and by_name.food.food_name == "Chuối tiêu"


def test_unknown_food_returns_none(tmp_path: Path) -> None:
    path = tmp_path / "food.csv"
    _write_csv(path, [BASE_ROW])
    service = NutritionLookupService(_load(path), source=_source())

    assert service.find_by_code("F999") is None
    assert service.find_by_name("Thực phẩm không tồn tại") is None
    assert service.find_in_query("Thực phẩm không tồn tại") is None


def test_empty_service_is_a_valid_fallback() -> None:
    service = NutritionLookupService(records=(), source=None)

    assert service.food_names == ()
    assert service.find_by_code("F001") is None
    assert service.find_by_name("Gạo tẻ") is None
    assert service.find_in_query("F001 có bao nhiêu kcal?") is None


def test_mismatched_source_metadata_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "food.csv"
    _write_csv(path, [BASE_ROW])

    with pytest.raises(ValueError, match="do not match"):
        NutritionLookupService(_load(path), source=_source().model_copy(
            update={"document_id": "other-table"}
        ))


def test_source_is_required_for_non_empty_records(tmp_path: Path) -> None:
    path = tmp_path / "food.csv"
    _write_csv(path, [BASE_ROW])

    with pytest.raises(ValueError, match="Source metadata is required"):
        NutritionLookupService(_load(path), source=None)
