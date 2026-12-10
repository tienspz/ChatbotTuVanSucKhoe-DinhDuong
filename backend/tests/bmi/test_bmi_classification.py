import csv
from decimal import Decimal
from pathlib import Path

import pytest

from app.services.bmi.loader import (
    REQUIRED_COLUMNS,
    BmiValidationError,
    load_bmi_classification_csv,
)
from app.services.bmi.service import BmiClassificationService
from app.services.structured.models import StructuredSourceMetadata


BASE_ROWS = [
    {
        "stt": "1",
        "category": "Thiếu cân",
        "bmi_min": "0",
        "bmi_max": "18.5",
        "risk_level": "Thấp",
        "advice": "Tăng khẩu phần ăn đủ năng lượng và đạm.",
    },
    {
        "stt": "2",
        "category": "Bình thường",
        "bmi_min": "18.5",
        "bmi_max": "23.0",
        "risk_level": "Thấp",
        "advice": "Duy trì chế độ ăn cân bằng và vận động đều đặn.",
    },
    {
        "stt": "3",
        "category": "Thừa cân",
        "bmi_min": "23.0",
        "bmi_max": "25.0",
        "risk_level": "Trung bình",
        "advice": "Giảm đồ uống ngọt và tăng vận động.",
    },
    {
        "stt": "4",
        "category": "Béo phì độ I",
        "bmi_min": "25.0",
        "bmi_max": "30.0",
        "risk_level": "Cao",
        "advice": "Tham khảo chuyên gia dinh dưỡng.",
    },
    {
        "stt": "5",
        "category": "Béo phì độ II",
        "bmi_min": "30.0",
        "bmi_max": "35.0",
        "risk_level": "Rất cao",
        "advice": "Nên được đánh giá bởi bác sĩ.",
    },
    {
        "stt": "6",
        "category": "Béo phì độ III",
        "bmi_min": "35.0",
        "bmi_max": "",
        "risk_level": "Rất cao",
        "advice": "Cần được quản lý bởi bác sĩ chuyên khoa.",
    },
]


def _write_csv(
    path: Path,
    rows: list[dict[str, str]],
    *,
    fieldnames: list[str] | None = None,
) -> None:
    selected_fields = fieldnames or list(REQUIRED_COLUMNS)
    with path.open("w", encoding="utf-8", newline="") as target:
        writer = csv.DictWriter(target, fieldnames=selected_fields)
        writer.writeheader()
        writer.writerows(rows)


def _load(path: Path):
    return load_bmi_classification_csv(
        path,
        source_document_id="bmi-classification-table",
    )


def _source() -> StructuredSourceMetadata:
    return StructuredSourceMetadata(
        document_id="bmi-classification-table",
        title="Phân loại BMI",
        provenance_type="derived_from_official_web",
        publisher="Bộ Y tế Việt Nam",
        audience="Người trưởng thành",
        region="Việt Nam",
    )


def _service(tmp_path: Path) -> BmiClassificationService:
    path = tmp_path / "bmi.csv"
    _write_csv(path, BASE_ROWS)
    return BmiClassificationService(_load(path), source=_source())


def test_valid_csv_loads_six_ordered_ranges(tmp_path: Path) -> None:
    service = _service(tmp_path)

    assert len(service.all_ranges().ranges) == 6
    assert service.all_ranges().ranges[0].category == "Thiếu cân"
    assert service.all_ranges().ranges[-1].bmi_max is None
    assert service.all_ranges().source is not None
    assert service.all_ranges().source.document_id == "bmi-classification-table"


def test_range_boundaries_are_min_inclusive_and_max_exclusive(tmp_path: Path) -> None:
    service = _service(tmp_path)

    assert service.classify("18.4").classification.category == "Thiếu cân"
    assert service.classify("18.5").classification.category == "Bình thường"
    assert service.classify("22.9").classification.category == "Bình thường"
    assert service.classify("23.0").classification.category == "Thừa cân"
    assert service.classify("25.0").classification.category == "Béo phì độ I"
    assert service.classify("35.0").classification.category == "Béo phì độ III"


def test_middle_row_without_max_is_rejected(tmp_path: Path) -> None:
    rows = [dict(row) for row in BASE_ROWS]
    rows[2]["bmi_max"] = ""
    path = tmp_path / "bmi.csv"
    _write_csv(path, rows)

    with pytest.raises(BmiValidationError, match="bmi_max"):
        _load(path)


def test_overlapping_or_gapped_ranges_are_rejected(tmp_path: Path) -> None:
    overlap = [dict(row) for row in BASE_ROWS]
    overlap[1]["bmi_max"] = "24.0"
    overlap_path = tmp_path / "overlap.csv"
    _write_csv(overlap_path, overlap)
    with pytest.raises(BmiValidationError, match="continuous"):
        _load(overlap_path)

    gap = [dict(row) for row in BASE_ROWS]
    gap[1]["bmi_max"] = "22.0"
    gap_path = tmp_path / "gap.csv"
    _write_csv(gap_path, gap)
    with pytest.raises(BmiValidationError, match="continuous"):
        _load(gap_path)


def test_inverted_range_is_rejected(tmp_path: Path) -> None:
    rows = [dict(row) for row in BASE_ROWS]
    rows[1]["bmi_min"] = "23.0"
    rows[1]["bmi_max"] = "23.0"
    path = tmp_path / "bmi.csv"
    _write_csv(path, rows)

    with pytest.raises(BmiValidationError, match="bmi_min"):
        _load(path)


def test_negative_bmi_is_rejected(tmp_path: Path) -> None:
    rows = [dict(row) for row in BASE_ROWS]
    rows[0]["bmi_min"] = "-1"
    path = tmp_path / "bmi.csv"
    _write_csv(path, rows)

    with pytest.raises(BmiValidationError, match="bmi_min"):
        _load(path)


def test_empty_csv_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "bmi.csv"
    _write_csv(path, [])

    with pytest.raises(BmiValidationError, match="empty"):
        _load(path)


def test_missing_required_column_is_rejected(tmp_path: Path) -> None:
    fields = [column for column in REQUIRED_COLUMNS if column != "category"]
    rows = [{key: value for key, value in row.items() if key in fields} for row in BASE_ROWS]
    path = tmp_path / "bmi.csv"
    _write_csv(path, rows, fieldnames=fields)

    with pytest.raises(BmiValidationError, match="category"):
        _load(path)


def test_classify_accepts_decimal_comma_and_numeric_types(tmp_path: Path) -> None:
    service = _service(tmp_path)

    assert service.classify("22,9").classification.category == "Bình thường"
    assert service.classify(Decimal("23.0")).classification.category == "Thừa cân"
    assert service.classify(24).classification.category == "Thừa cân"


def test_invalid_bmi_value_returns_none(tmp_path: Path) -> None:
    service = _service(tmp_path)

    assert service.classify(-1) is None
    assert service.classify("không hợp lệ") is None


def test_empty_service_is_a_valid_fallback() -> None:
    service = BmiClassificationService(records=(), source=None)

    assert service.classify(22.5) is None
    assert service.all_ranges() is None


def test_source_is_required_for_non_empty_records(tmp_path: Path) -> None:
    path = tmp_path / "bmi.csv"
    _write_csv(path, BASE_ROWS)

    with pytest.raises(ValueError, match="Source metadata is required"):
        BmiClassificationService(_load(path), source=None)


def test_mismatched_source_metadata_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "bmi.csv"
    _write_csv(path, BASE_ROWS)

    with pytest.raises(ValueError, match="do not match"):
        BmiClassificationService(
            _load(path),
            source=_source().model_copy(update={"document_id": "other-table"}),
        )
