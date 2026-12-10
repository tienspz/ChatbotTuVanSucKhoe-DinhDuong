import csv
from decimal import Decimal, InvalidOperation
from pathlib import Path

from pydantic import ValidationError

from app.services.bmi.models import BmiClassificationRecord


REQUIRED_COLUMNS = (
    "stt",
    "category",
    "bmi_min",
    "bmi_max",
    "risk_level",
    "advice",
)
CONTINUITY_TOLERANCE = Decimal("0.0001")


class BmiValidationError(ValueError):
    """Raised when the structured BMI classification table is invalid."""


def load_bmi_classification_csv(
    path: Path,
    *,
    source_document_id: str,
) -> tuple[BmiClassificationRecord, ...]:
    """Load a contiguous, non-overlapping BMI classification table."""
    resolved_path = path.resolve()
    if not resolved_path.is_file():
        raise BmiValidationError(f"BMI classification CSV does not exist: {path}")

    try:
        with resolved_path.open("r", encoding="utf-8-sig", newline="") as source_file:
            reader = csv.DictReader(source_file)
            columns = set(reader.fieldnames or ())
            missing_columns = [column for column in REQUIRED_COLUMNS if column not in columns]
            if missing_columns:
                raise BmiValidationError(
                    "BMI classification CSV is missing required columns: "
                    + ", ".join(missing_columns)
                )
            rows = list(reader)
    except UnicodeDecodeError as exc:
        raise BmiValidationError(
            f"BMI classification CSV must use UTF-8 encoding: {path}"
        ) from exc

    if not rows:
        raise BmiValidationError(f"BMI classification CSV is empty: {path}")

    records: list[BmiClassificationRecord] = []
    for row_number, row in enumerate(rows, start=2):
        category = (row.get("category") or "").strip()
        risk_level = (row.get("risk_level") or "").strip()
        advice = (row.get("advice") or "").strip()
        if not category:
            raise BmiValidationError(f"Missing category at CSV row {row_number}")
        if not risk_level:
            raise BmiValidationError(f"Missing risk_level at CSV row {row_number}")
        if not advice:
            raise BmiValidationError(f"Missing advice at CSV row {row_number}")

        bmi_min = _parse_decimal(row.get("bmi_min"), "bmi_min", row_number)
        bmi_max = _parse_optional_decimal(row.get("bmi_max"), "bmi_max", row_number)
        if bmi_min < 0:
            raise BmiValidationError(
                f"Negative value for bmi_min at CSV row {row_number}"
            )
        if bmi_max is not None and bmi_min >= bmi_max:
            raise BmiValidationError(
                f"bmi_min must be less than bmi_max at CSV row {row_number}"
            )

        try:
            records.append(
                BmiClassificationRecord(
                    sequence_number=_parse_required_integer(row, "stt", row_number),
                    category=category,
                    bmi_min=bmi_min,
                    bmi_max=bmi_max,
                    risk_level=risk_level,
                    advice=advice,
                    source_document_id=source_document_id,
                )
            )
        except ValidationError as exc:
            raise BmiValidationError(
                f"Invalid BMI data at CSV row {row_number}: {exc}"
            ) from exc

    records.sort(key=lambda record: record.bmi_min)

    seen_minimums: set[Decimal] = set()
    for index, record in enumerate(records):
        if record.bmi_min in seen_minimums:
            raise BmiValidationError(
                f"Duplicate bmi_min '{record.bmi_min}' in BMI classification CSV"
            )
        seen_minimums.add(record.bmi_min)
        if record.bmi_max is None and index != len(records) - 1:
            raise BmiValidationError(
                "Only the last BMI row may leave bmi_max empty"
            )
        if index == 0:
            continue
        previous = records[index - 1]
        if (
            previous.bmi_max is None
            or abs(previous.bmi_max - record.bmi_min) > CONTINUITY_TOLERANCE
        ):
            raise BmiValidationError(
                "BMI ranges must be continuous and non-overlapping "
                f"between '{previous.category}' and '{record.category}'"
            )

    return tuple(records)


def _parse_required_integer(
    row: dict[str, str | None],
    field: str,
    row_number: int,
) -> int:
    raw_value = (row.get(field) or "").strip()
    if not raw_value:
        raise BmiValidationError(f"Missing {field} at CSV row {row_number}")
    try:
        return int(raw_value)
    except ValueError as exc:
        raise BmiValidationError(
            f"Invalid integer for {field} at CSV row {row_number}: {raw_value!r}"
        ) from exc


def _parse_decimal(value: str | None, field: str, row_number: int) -> Decimal:
    raw_value = (value or "").strip()
    if not raw_value:
        raise BmiValidationError(f"Missing {field} at CSV row {row_number}")
    return _to_decimal(raw_value, field, row_number)


def _parse_optional_decimal(
    value: str | None,
    field: str,
    row_number: int,
) -> Decimal | None:
    raw_value = (value or "").strip()
    if not raw_value:
        return None
    return _to_decimal(raw_value, field, row_number)


def _to_decimal(value: str, field: str, row_number: int) -> Decimal:
    try:
        parsed = Decimal(value.replace(",", "."))
    except InvalidOperation as exc:
        raise BmiValidationError(
            f"Invalid number for {field} at CSV row {row_number}: {value!r}"
        ) from exc
    if not parsed.is_finite():
        raise BmiValidationError(
            f"Invalid number for {field} at CSV row {row_number}: {value!r}"
        )
    return parsed
