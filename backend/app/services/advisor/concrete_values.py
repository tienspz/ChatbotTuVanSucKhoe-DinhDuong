"""Shared concrete-value extraction for answer validation and evaluation."""

import re
from decimal import Decimal, InvalidOperation

from app.services.structured.normalization import normalize_lookup_text


FOOD_CODE_PATTERN = re.compile(r"\bF\d{3,4}\b", re.IGNORECASE)
CONCRETE_VALUE_PATTERN = re.compile(
    r"(?<![\w])\d+(?:[.,]\d+)?(?:\s*/\s*\d+(?:[.,]\d+)?)?(?:\s*%)?(?![\w])"
)
SPELLED_NUMBERS = {
    "mot": "1",
    "one": "1",
    "hai": "2",
    "two": "2",
    "ba": "3",
    "three": "3",
    "bon": "4",
    "four": "4",
    "nam": "5",
    "five": "5",
    "sau": "6",
    "six": "6",
    "bay": "7",
    "seven": "7",
    "tam": "8",
    "eight": "8",
    "chin": "9",
    "nine": "9",
    "muoi": "10",
    "ten": "10",
}
COUNT_UNITS = "ngay|days?|tuan|weeks?|phut|minutes?|gio|hours?"

# (value, unit) pairs keep nutrition units from being silently converted.
VALUE_UNIT_PATTERN = re.compile(
    r"(?<![\w.,])(\d+(?:[.,]\d+)?)\s*"
    r"(mmol\s*/\s*l|mg\s*/\s*dl|mcg|µg|ug|mg|kg|kcal|kj|iu|g|l|ml|%|mmhg)(?![\w])",
    re.IGNORECASE,
)
UNIT_ALIASES = {
    "microgram": "mcg",
    "µg": "mcg",
    "ug": "mcg",
    "mcg": "mcg",
    "milligram": "mg",
    "mg": "mg",
    "gram": "g",
    "g": "g",
    "kilogram": "kg",
    "kg": "kg",
    "kilocalorie": "kcal",
    "kcal": "kcal",
    "kj": "kj",
    "iu": "iu",
    "ml": "ml",
    "l": "l",
    "%": "%",
    "mmol/l": "mmol/l",
    "mg/dl": "mg/dl",
    "mmhg": "mmhg",
}


def extract_value_unit_pairs(text: str) -> set[tuple[str, str]]:
    """Extract ``(normalized value, normalized unit)`` pairs from text."""
    pairs: set[tuple[str, str]] = set()
    for match in VALUE_UNIT_PATTERN.finditer(text or ""):
        value = normalize_concrete_value(match.group(1))
        unit_key = re.sub(r"\s+", "", match.group(2)).casefold()
        unit = UNIT_ALIASES.get(unit_key)
        if unit:
            pairs.add((value, unit))
    return pairs


def extract_concrete_values(text: str) -> set[str]:
    values = {
        normalize_concrete_value(value)
        for value in FOOD_CODE_PATTERN.findall(text)
        + CONCRETE_VALUE_PATTERN.findall(text)
    }
    normalized = normalize_lookup_text(text)
    for word, value in SPELLED_NUMBERS.items():
        if re.search(
            rf"(?<![a-z0-9]){word}\s+(?:{COUNT_UNITS})(?![a-z0-9])",
            normalized,
        ):
            values.add(value)
    return values


def normalize_concrete_value(value: str) -> str:
    compact = re.sub(r"\s+", "", value).replace(",", ".").upper()
    suffix = "%" if compact.endswith("%") else ""
    numeric = compact.removesuffix("%")
    if "/" in numeric:
        return "/".join(_canonical_decimal(part) for part in numeric.split("/")) + suffix
    try:
        return _canonical_decimal(numeric) + suffix
    except InvalidOperation:
        return compact


def _canonical_decimal(value: str) -> str:
    return format(Decimal(value).normalize(), "f")
