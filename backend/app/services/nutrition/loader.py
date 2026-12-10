import csv
from decimal import Decimal, InvalidOperation
from pathlib import Path

from pydantic import ValidationError

from app.services.nutrition.models import FoodRecord
from app.services.structured.normalization import normalize_lookup_text


REQUIRED_COLUMNS = (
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
NUTRIENT_FIELDS = (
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
)


class NutritionValidationError(ValueError):
    """Raised when structured food composition data is invalid."""


def load_food_composition_csv(
    path: Path,
    *,
    source_document_id: str,
) -> tuple[FoodRecord, ...]:
    """Load a UTF-8 CSV of food nutrients measured per 100 g."""
    resolved_path = path.resolve()
    if not resolved_path.is_file():
        raise NutritionValidationError(f"Nutrition CSV does not exist: {path}")

    try:
        with resolved_path.open("r", encoding="utf-8-sig", newline="") as source_file:
            reader = csv.DictReader(source_file)
            columns = set(reader.fieldnames or ())
            missing_columns = [column for column in REQUIRED_COLUMNS if column not in columns]
            if missing_columns:
                raise NutritionValidationError(
                    "Nutrition CSV is missing required columns: "
                    + ", ".join(missing_columns)
                )
            rows = list(reader)
    except UnicodeDecodeError as exc:
        raise NutritionValidationError(
            f"Nutrition CSV must use UTF-8 encoding: {path}"
        ) from exc

    if not rows:
        raise NutritionValidationError(f"Nutrition CSV is empty: {path}")

    records: list[FoodRecord] = []
    seen_codes: set[str] = set()
    seen_names: set[str] = set()
    for row_number, row in enumerate(rows, start=2):
        food_code = (row.get("food_code") or "").strip()
        if not food_code:
            raise NutritionValidationError(
                f"Missing food_code at CSV row {row_number}"
            )
        normalized_code = food_code.casefold()
        if normalized_code in seen_codes:
            raise NutritionValidationError(
                f"Duplicate food_code '{food_code}' at CSV row {row_number}"
            )
        seen_codes.add(normalized_code)

        food_name = (row.get("food_name") or "").strip()
        if not food_name:
            raise NutritionValidationError(
                f"Missing food_name at CSV row {row_number}"
            )
        normalized_name = normalize_lookup_text(food_name)
        if normalized_name in seen_names:
            raise NutritionValidationError(
                f"Duplicate food_name '{food_name}' at CSV row {row_number}"
            )
        seen_names.add(normalized_name)

        try:
            records.append(
                FoodRecord(
                    sequence_number=_parse_required_integer(row, "stt", row_number),
                    food_code=food_code,
                    food_name=food_name,
                    food_group=(row.get("food_group") or "").strip(),
                    energy_kcal=_parse_optional_decimal(
                        row, "energy_kcal", row_number
                    ),
                    protein_g=_parse_optional_decimal(row, "protein_g", row_number),
                    carbohydrate_g=_parse_optional_decimal(
                        row, "carbohydrate_g", row_number
                    ),
                    fat_g=_parse_optional_decimal(row, "fat_g", row_number),
                    fiber_g=_parse_optional_decimal(row, "fiber_g", row_number),
                    sugar_g=_parse_optional_decimal(row, "sugar_g", row_number),
                    sodium_mg=_parse_optional_decimal(row, "sodium_mg", row_number),
                    calcium_mg=_parse_optional_decimal(row, "calcium_mg", row_number),
                    iron_mg=_parse_optional_decimal(row, "iron_mg", row_number),
                    vitamin_c_mg=_parse_optional_decimal(
                        row, "vitamin_c_mg", row_number
                    ),
                    notes=_optional_text(row.get("notes")),
                    source_document_id=source_document_id,
                )
            )
        except ValidationError as exc:
            raise NutritionValidationError(
                f"Invalid nutrition data at CSV row {row_number}: {exc}"
            ) from exc

    return tuple(records)


def _optional_text(value: str | None) -> str | None:
    stripped = (value or "").strip()
    return stripped or None


def _parse_required_integer(
    row: dict[str, str | None],
    field: str,
    row_number: int,
) -> int:
    raw_value = (row.get(field) or "").strip()
    if not raw_value:
        raise NutritionValidationError(f"Missing {field} at CSV row {row_number}")
    try:
        return int(raw_value)
    except ValueError as exc:
        raise NutritionValidationError(
            f"Invalid integer for {field} at CSV row {row_number}: {raw_value!r}"
        ) from exc


def _parse_optional_decimal(
    row: dict[str, str | None],
    field: str,
    row_number: int,
) -> Decimal | None:
    raw_value = (row.get(field) or "").strip()
    if not raw_value:
        return None
    normalized_value = raw_value.replace(",", ".")
    try:
        value = Decimal(normalized_value)
    except InvalidOperation as exc:
        raise NutritionValidationError(
            f"Invalid number for {field} at CSV row {row_number}: {raw_value!r}"
        ) from exc
    if not value.is_finite():
        raise NutritionValidationError(
            f"Invalid number for {field} at CSV row {row_number}: {raw_value!r}"
        )
    if value < 0:
        raise NutritionValidationError(
            f"Negative value for {field} at CSV row {row_number}: {raw_value!r}"
        )
    return value
