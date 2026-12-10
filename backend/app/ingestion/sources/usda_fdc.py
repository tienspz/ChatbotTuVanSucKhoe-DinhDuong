"""USDA FoodData Central adapter: a small, explicit API sample for the DB branch."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from app.ingestion.http import FetchError
from app.ingestion.models import IngestionResult, SourceSpec
from app.ingestion.sources.base import SourceContext

SOURCE_ID = "usda_fdc"
API_URL = "https://api.nal.usda.gov/fdc/v1/foods/search"
QUERIES = (
    ("cooked white rice", ("rice", "white", "cooked"), ("glutinous", "sweet", "fried")),
    ("chicken breast cooked", ("chicken", "breast", "cooked"), ("breaded", "fried", "tenders")),
    ("tofu", ("tofu",), ("yogurt", "frozen", "dessert")),
    ("banana raw", ("banana", "raw"), ("dehydrated", "chips")),
    ("sweet potato cooked", ("sweet", "potato", "cooked"), ("fries", "canned", "ingredient")),
    ("spinach raw", ("spinach", "raw"), ("cooked", "canned")),
    ("milk", ("milk",), ("chocolate", "condensed", "buttermilk", "yogurt")),
    ("egg cooked", ("egg", "cooked"), ("duck", "goose", "quail", "breaded")),
)
NUTRIENT_NUMBERS = {
    "208": "energy_kcal",
    "203": "protein_g",
    "205": "carbohydrate_g",
    "204": "fat_g",
    "291": "fiber_g",
    "269": "sugar_g",
    "307": "sodium_mg",
    "301": "calcium_mg",
    "303": "iron_mg",
    "401": "vitamin_c_mg",
}
GENERIC_DATA_TYPES = {"Foundation", "SR Legacy", "Survey (FNDDS)"}


def _as_float(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if number >= 0 else None


def parse_food_item(item: dict[str, Any]) -> dict[str, Any] | None:
    """Map one FDC search hit to the unified food row; missing values stay null."""
    fdc_id = item.get("fdcId")
    description = (item.get("description") or "").strip()
    if not fdc_id or not description:
        return None

    nutrients: dict[str, float] = {}
    for nutrient in item.get("foodNutrients") or ():
        if not isinstance(nutrient, dict):
            continue
        number = str(nutrient.get("nutrientNumber") or "")
        field = NUTRIENT_NUMBERS.get(number)
        if field is None or field in nutrients:
            continue
        value = _as_float(nutrient.get("value"))
        if value is None:
            value = _as_float(nutrient.get("amount"))
        if value is not None:
            nutrients[field] = value

    if not nutrients:
        return None

    row: dict[str, Any] = {
        "food_code": f"USDA-{fdc_id}",
        "food_name": description,
        "food_group": (item.get("foodCategory") or "USDA FoodData Central").strip(),
        "serving_size_g": 100,
        "source_id": SOURCE_ID,
        "notes": f"USDA dataType={item.get('dataType') or 'unknown'}; per 100 g",
    }
    for field in NUTRIENT_NUMBERS.values():
        row[field] = nutrients.get(field)
    return row


def _write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    resolved = path.resolve()
    resolved.parent.mkdir(parents=True, exist_ok=True)
    temporary = resolved.with_suffix(resolved.suffix + ".tmp")
    with temporary.open("w", encoding="utf-8", newline="\n") as target:
        for row in rows:
            target.write(json.dumps(row, ensure_ascii=False) + "\n")
    os.replace(temporary, resolved)


def ingest(spec: SourceSpec, context: SourceContext) -> IngestionResult:
    api_key = (
        context.api_keys.get("FDC_API_KEY")
        or os.environ.get("FDC_API_KEY")
        or "DEMO_KEY"
    )
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    failures: list[str] = []
    http_status: int | None = None

    for query in QUERIES:
        for query, required, excluded in QUERIES:
            params = (
                f"api_key={api_key}&query={query.replace(' ', '+')}&pageSize=10"
            )
            try:
                payload, result = context.fetcher.get_json(f"{API_URL}?{params}")
                http_status = result.status_code
            except FetchError as exc:
                failures.append(f"{query}: {exc}")
                if exc.status_code == 429:
                    failures.append("USDA rate limit reached; stopping this run")
                    break
                continue
            if not isinstance(payload, dict):
                failures.append(f"{query}: unexpected JSON payload")
                continue
            selected: dict[str, Any] | None = None
            for item in payload.get("foods") or ():
                if not isinstance(item, dict):
                    continue
                if item.get("dataType") not in GENERIC_DATA_TYPES:
                    continue
                description = str(item.get("description") or "").casefold()
                if not all(token in description for token in required):
                    continue
                if any(token in description for token in excluded):
                    continue
                row = parse_food_item(item)
                if row is None or row["food_code"] in seen:
                    continue
                selected = row
                break
            if selected is None:
                failures.append(f"{query}: no generic match matched the required terms")
                continue
            seen.add(selected["food_code"])
            rows.append(selected)

    if not rows:
        return IngestionResult.failed(
            SOURCE_ID,
            "No USDA food rows could be parsed" + (f" ({'; '.join(failures[:3])})" if failures else ""),
            notes="API may be rate-limited; retry later or set FDC_API_KEY",
        )

    if failures:
        return IngestionResult.failed(
            SOURCE_ID,
            "; ".join(failures[:3]),
            notes=(
                "Partial or rate-limited API run; previous usda_foods.jsonl was "
                "kept unchanged so the database never mixes runs."
            ),
        )

    target = context.paths.processed_structured_dir / f"{SOURCE_ID}_foods.jsonl"
    _write_jsonl(target, rows)
    note = f"Wrote {len(rows)} foods from {len(QUERIES)}/{len(QUERIES)} API queries"
    return IngestionResult(
        source_id=SOURCE_ID,
        status="OK",
        notes=note,
        records=len(rows),
        urls=(API_URL,),
        local_paths=(str(target),),
        http_status=http_status,
        content_type="application/json",
        bytes_written=target.stat().st_size,
    )
