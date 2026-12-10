"""SQLite food database and deterministic repository for the structured branch."""

from __future__ import annotations

import json
import os
import re
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from threading import RLock
from typing import Any, Iterable

from pydantic import BaseModel, ConfigDict, Field

from app.ingestion.paths import IngestionPaths
from app.services.nutrition.loader import load_food_composition_csv
from app.services.structured.models import StructuredSourceMetadata
from app.services.structured.normalization import normalize_lookup_text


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


@dataclass(frozen=True)
class NutrientDefinition:
    name: str
    field: str
    label: str
    unit: str


NUTRIENTS: dict[str, NutrientDefinition] = {
    "energy": NutrientDefinition("energy", "energy_kcal", "năng lượng", "kcal"),
    "protein": NutrientDefinition("protein", "protein_g", "đạm", "g"),
    "carbohydrate": NutrientDefinition("carbohydrate", "carbohydrate_g", "carbohydrate", "g"),
    "fat": NutrientDefinition("fat", "fat_g", "chất béo", "g"),
    "fiber": NutrientDefinition("fiber", "fiber_g", "chất xơ", "g"),
    "sugar": NutrientDefinition("sugar", "sugar_g", "đường", "g"),
    "sodium": NutrientDefinition("sodium", "sodium_mg", "natri", "mg"),
    "calcium": NutrientDefinition("calcium", "calcium_mg", "canxi", "mg"),
    "iron": NutrientDefinition("iron", "iron_mg", "sắt", "mg"),
    "vitamin_c": NutrientDefinition("vitamin_c", "vitamin_c_mg", "vitamin C", "mg"),
}
NUTRIENT_ALIASES: dict[str, str] = {
    "energy": "energy",
    "nang luong": "energy",
    "calo": "energy",
    "kcal": "energy",
    "protein": "protein",
    "chat dam": "protein",
    "dam": "protein",
    "carbohydrate": "carbohydrate",
    "carb": "carbohydrate",
    "tinh bot": "carbohydrate",
    "chat beo": "fat",
    "beo": "fat",
    "fat": "fat",
    "lipid": "fat",
    "chat xo": "fiber",
    "fiber": "fiber",
    "duong": "sugar",
    "sugar": "sugar",
    "natri": "sodium",
    "sodium": "sodium",
    "muoi": "sodium",
    "canxi": "calcium",
    "calcium": "calcium",
    "sat": "iron",
    "iron": "iron",
    "vitamin c": "vitamin_c",
    "vitamin_c": "vitamin_c",
    "vit c": "vitamin_c",
}


class FoodDatabaseError(ValueError):
    """Base error for deterministic database lookups."""


class UnknownNutrientError(FoodDatabaseError):
    pass


class FoodNotFoundError(FoodDatabaseError):
    pass


class FoodItem(BaseModel):
    model_config = ConfigDict(frozen=True)

    food_code: str
    food_name: str
    food_group: str
    serving_size_g: float = 100.0
    energy_kcal: float | None = None
    protein_g: float | None = None
    carbohydrate_g: float | None = None
    fat_g: float | None = None
    fiber_g: float | None = None
    sugar_g: float | None = None
    sodium_mg: float | None = None
    calcium_mg: float | None = None
    iron_mg: float | None = None
    vitamin_c_mg: float | None = None
    source_id: str
    notes: str | None = None

    def nutrient_value(self, field: str) -> float | None:
        return getattr(self, field)

    def to_food_dict(self) -> dict[str, Any]:
        data = self.model_dump(mode="json", exclude={"source_id"})
        data["source_document_id"] = self.source_id
        return data


class FoodSource(BaseModel):
    model_config = ConfigDict(frozen=True)

    source_id: str = Field(min_length=1)
    title: str = Field(min_length=1)
    url: str | None = None
    publisher: str | None = None
    license: str = Field(min_length=1)
    provenance_type: str = Field(min_length=1)
    language: str = "vi"
    effective_date: str | None = None


class ComparisonResult(BaseModel):
    model_config = ConfigDict(frozen=True)

    nutrient: str
    label: str
    unit: str
    food_a: FoodItem
    food_b: FoodItem
    value_a: float | None
    value_b: float | None
    difference: float | None
    higher: str | None
    lower: str | None
    missing: tuple[str, ...] = ()


class DatabaseBuildReport(BaseModel):
    database_path: Path
    sources: int
    foods: int
    legacy_rows: int
    usda_rows: int
    skipped_rows: int


class FoodDatabaseRepository:
    """Read-only repository with exact/substring lookup, compare and ranking."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection
        self._connection.row_factory = sqlite3.Row
        self._connection_lock = RLock()
        self._names: tuple[str, ...] | None = None

    @classmethod
    def from_path(cls, path: Path) -> "FoodDatabaseRepository":
        resolved = path.resolve()
        if not resolved.is_file():
            raise FoodDatabaseError(f"Food database does not exist: {path}")
        connection = sqlite3.connect(
            f"file:{resolved.as_posix()}?mode=ro",
            uri=True,
            check_same_thread=False,
        )
        return cls(connection)

    def close(self) -> None:
        with self._connection_lock:
            self._connection.close()

    def __enter__(self) -> "FoodDatabaseRepository":
        return self

    def __exit__(self, *args: object) -> None:
        self.close()

    @property
    def all_names(self) -> tuple[str, ...]:
        with self._connection_lock:
            if self._names is None:
                rows = self._connection.execute(
                    "SELECT food_name FROM foods "
                    "ORDER BY length(food_name) DESC, food_name"
                ).fetchall()
                self._names = tuple(str(row["food_name"]) for row in rows)
            return self._names

    def all_foods(self) -> tuple[FoodItem, ...]:
        """Return every stored food row in deterministic order."""
        with self._connection_lock:
            rows = self._connection.execute(
                "SELECT * FROM foods ORDER BY source_id, food_code"
            ).fetchall()
        return tuple(self._row_to_food(row) for row in rows)

    def _row_to_food(self, row: sqlite3.Row) -> FoodItem:
        return FoodItem(
            food_code=str(row["food_code"]),
            food_name=str(row["food_name"]),
            food_group=str(row["food_group"] or ""),
            serving_size_g=float(row["serving_size_g"] or 100),
            **{field: row[field] for field in NUTRIENT_FIELDS},
            source_id=str(row["source_id"]),
            notes=row["notes"],
        )

    def lookup(self, text: str, *, limit: int = 5) -> tuple[FoodItem, ...]:
        query = text.strip()
        normalized = normalize_lookup_text(query)
        if not normalized:
            return ()
        with self._connection_lock:
            rows: list[sqlite3.Row] = []
            if query:
                rows = self._connection.execute(
                    "SELECT * FROM foods WHERE food_code = ? COLLATE NOCASE LIMIT ?",
                    (query, limit),
                ).fetchall()
            if not rows:
                rows = self._connection.execute(
                    "SELECT * FROM foods WHERE food_name_normalized = ? LIMIT ?",
                    (normalized, limit),
                ).fetchall()
            if not rows:
                rows = self._connection.execute(
                    "SELECT * FROM foods WHERE food_name_normalized LIKE ? "
                    "ORDER BY length(food_name_normalized) LIMIT ?",
                    (f"%{normalized}%", limit),
                ).fetchall()
            if not rows:
                tokens = [token for token in normalized.split() if len(token) >= 2]
                if tokens:
                    clause = " AND ".join(
                        "food_name_normalized LIKE ?" for _ in tokens
                    )
                    parameters = [f"%{token}%" for token in tokens]
                    rows = self._connection.execute(
                        f"SELECT * FROM foods WHERE {clause} "
                        "ORDER BY length(food_name_normalized) LIMIT ?",
                        (*parameters, limit),
                    ).fetchall()
            return tuple(self._row_to_food(row) for row in rows)

    def get(self, text: str) -> FoodItem:
        matches = self.lookup(text, limit=1)
        if not matches:
            raise FoodNotFoundError(f"Không tìm thấy thực phẩm: {text}")
        return matches[0]

    def match_names(self, text: str) -> tuple[str, ...]:
        """Return known food names in order of first appearance in ``text``."""
        normalized = normalize_lookup_text(text)
        found: list[tuple[int, int, str]] = []
        for name in self.all_names:
            needle = normalize_lookup_text(name)
            if not needle:
                continue
            match = re.search(
                rf"(?<![a-z0-9]){re.escape(needle)}(?![a-z0-9])",
                normalized,
            )
            if match:
                found.append((match.start(), -len(needle), name))
        found.sort()
        selected: list[str] = []
        for _, _, name in found:
            if name not in selected:
                selected.append(name)
        return tuple(selected)

    def compare(self, food_a: str, food_b: str, nutrient: str) -> ComparisonResult:
        canonical, definition = resolve_nutrient(nutrient)
        first = self.get(food_a)
        second = self.get(food_b)
        value_a = first.nutrient_value(definition.field)
        value_b = second.nutrient_value(definition.field)
        missing: list[str] = []
        if value_a is None:
            missing.append(first.food_name)
        if value_b is None:
            missing.append(second.food_name)
        difference = (
            abs(value_a - value_b)
            if value_a is not None and value_b is not None
            else None
        )
        higher = lower = None
        if difference is not None and value_a != value_b:
            higher = first.food_name if value_a > value_b else second.food_name
            lower = second.food_name if value_a > value_b else first.food_name
        return ComparisonResult(
            nutrient=canonical,
            label=definition.label,
            unit=definition.unit,
            food_a=first,
            food_b=second,
            value_a=value_a,
            value_b=value_b,
            difference=difference,
            higher=higher,
            lower=lower,
            missing=tuple(missing),
        )

    def find_rich(
        self,
        nutrient: str,
        *,
        direction: str = "high",
        limit: int = 5,
    ) -> tuple[FoodItem, ...]:
        canonical, definition = resolve_nutrient(nutrient)
        del canonical
        if direction not in {"high", "low"}:
            raise FoodDatabaseError("direction must be 'high' or 'low'")
        order = "DESC" if direction == "high" else "ASC"
        with self._connection_lock:
            rows = self._connection.execute(
                f"SELECT * FROM foods WHERE {definition.field} IS NOT NULL "
                f"ORDER BY {definition.field} {order}, food_name LIMIT ?",
                (limit,),
            ).fetchall()
            return tuple(self._row_to_food(row) for row in rows)

    def source_for(self, source_id: str) -> StructuredSourceMetadata:
        with self._connection_lock:
            row = self._connection.execute(
                "SELECT * FROM food_sources WHERE source_id = ?", (source_id,)
            ).fetchone()
            if row is None:
                raise FoodDatabaseError(f"Unknown food source: {source_id}")
            return StructuredSourceMetadata(
                document_id=str(row["source_id"]),
                title=str(row["title"]),
                source_url=row["url"],
                publisher=row["publisher"],
                audience=None,
                region=None,
                version=None,
                effective_date=row["effective_date"],
                provenance_type=str(row["provenance_type"]),
            )

    def sources_for(self, items: Iterable[FoodItem]) -> tuple[StructuredSourceMetadata, ...]:
        seen: set[str] = set()
        sources: list[StructuredSourceMetadata] = []
        for item in items:
            if item.source_id in seen:
                continue
            seen.add(item.source_id)
            sources.append(self.source_for(item.source_id))
        return tuple(sources)


def resolve_nutrient(value: str) -> tuple[str, NutrientDefinition]:
    normalized = normalize_lookup_text(value).replace("-", " ").strip()
    key = NUTRIENT_ALIASES.get(normalized)
    if key is None:
        key = NUTRIENT_ALIASES.get(normalized.replace(" ", "_"))
    if key is None:
        raise UnknownNutrientError(f"Chất dinh dưỡng không được hỗ trợ: {value}")
    return key, NUTRIENTS[key]


def _float_or_none(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if number >= 0 else None


def _legacy_source(paths: IngestionPaths) -> FoodSource:
    manifest_path = paths.runtime_manifest_path
    if manifest_path.is_file():
        payload = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
        for entry in payload.get("documents", []):
            if entry.get("document_type") != "food_composition_table":
                continue
            provenance = entry.get("provenance") or {}
            applicability = entry.get("applicability") or {}
            return FoodSource(
                source_id=str(entry.get("document_id") or "food-composition-table"),
                title=str(entry.get("title") or "Bảng thành phần thực phẩm"),
                url=provenance.get("source_url"),
                publisher=applicability.get("publisher"),
                license="Dữ liệu biên soạn nội bộ; xem manifest runtime",
                provenance_type=str(
                    provenance.get("provenance_type") or "derived_from_official_web"
                ),
                effective_date=entry.get("effective_date"),
            )
    return FoodSource(
        source_id="food-composition-table",
        title="Bảng thành phần thực phẩm",
        url=None,
        publisher=None,
        license="Dữ liệu biên soạn nội bộ; xem manifest runtime",
        provenance_type="derived_from_official_web",
    )


def _usda_source() -> FoodSource:
    return FoodSource(
        source_id="usda_fdc",
        title="USDA FoodData Central",
        url="https://fdc.nal.usda.gov",
        publisher="U.S. Department of Agriculture",
        license="CC0 1.0",
        provenance_type="official_web",
        language="en",
    )


def _usda_rows_path(paths: IngestionPaths) -> Path:
    current = paths.processed_structured_dir / "usda_fdc_foods.jsonl"
    legacy = paths.processed_structured_dir / "usda_foods.jsonl"
    if current.is_file():
        return current
    return legacy


def _read_usda_rows(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8-sig") as source:
        for line_number, line in enumerate(source, start=1):
            stripped = line.strip()
            if not stripped:
                continue
            try:
                payload = json.loads(stripped)
            except json.JSONDecodeError as exc:
                raise FoodDatabaseError(
                    f"Invalid USDA JSONL at line {line_number}: {exc}"
                ) from exc
            if not isinstance(payload, dict):
                continue
            rows.append(payload)
    return rows


def rebuild_database(
    paths: IngestionPaths | None = None,
    *,
    database_path: Path | None = None,
    legacy_source: FoodSource | None = None,
) -> DatabaseBuildReport:
    """Rebuild the SQLite file atomically from CSV + processed USDA JSONL."""
    resolved_paths = paths or IngestionPaths()
    target = (database_path or resolved_paths.processed_structured_dir / "health_nutrition.sqlite3").resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix(target.suffix + ".tmp")
    if temporary.exists():
        temporary.unlink()

    source = legacy_source or _legacy_source(resolved_paths)
    legacy_records = load_food_composition_csv(
        resolved_paths.legacy_food_csv,
        source_document_id=source.source_id,
    )
    usda_rows = _read_usda_rows(_usda_rows_path(resolved_paths))
    usda_source = _usda_source()

    connection = sqlite3.connect(temporary)
    try:
        connection.execute("PRAGMA foreign_keys = ON")
        connection.executescript(
            """
            CREATE TABLE food_sources (
                source_id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                url TEXT,
                publisher TEXT,
                license TEXT NOT NULL,
                provenance_type TEXT NOT NULL,
                language TEXT,
                effective_date TEXT
            );
            CREATE TABLE foods (
                food_code TEXT PRIMARY KEY,
                food_name TEXT NOT NULL,
                food_name_normalized TEXT NOT NULL,
                food_group TEXT NOT NULL DEFAULT '',
                serving_size_g REAL NOT NULL DEFAULT 100,
                energy_kcal REAL,
                protein_g REAL,
                carbohydrate_g REAL,
                fat_g REAL,
                fiber_g REAL,
                sugar_g REAL,
                sodium_mg REAL,
                calcium_mg REAL,
                iron_mg REAL,
                vitamin_c_mg REAL,
                source_id TEXT NOT NULL REFERENCES food_sources(source_id),
                notes TEXT
            );
            CREATE INDEX idx_foods_name ON foods(food_name_normalized);
            CREATE INDEX idx_foods_source ON foods(source_id);
            """
        )
        connection.execute(
            "INSERT INTO food_sources VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                source.source_id,
                source.title,
                source.url,
                source.publisher,
                source.license,
                source.provenance_type,
                source.language,
                source.effective_date,
            ),
        )
        if usda_rows:
            connection.execute(
                "INSERT INTO food_sources VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    usda_source.source_id,
                    usda_source.title,
                    usda_source.url,
                    usda_source.publisher,
                    usda_source.license,
                    usda_source.provenance_type,
                    usda_source.language,
                    usda_source.effective_date,
                ),
            )

        legacy_count = 0
        for record in legacy_records:
            connection.execute(
                "INSERT INTO foods VALUES ("
                + ", ".join("?" for _ in range(17))
                + ")",
                (
                    record.food_code,
                    record.food_name,
                    normalize_lookup_text(record.food_name),
                    record.food_group,
                    float(record.serving_size_g),
                    *(
                        float(getattr(record, field)) if getattr(record, field) is not None else None
                        for field in NUTRIENT_FIELDS
                    ),
                    source.source_id,
                    record.notes,
                ),
            )
            legacy_count += 1

        usda_count = 0
        skipped = 0
        for row in usda_rows:
            food_code = str(row.get("food_code") or "").strip()
            food_name = str(row.get("food_name") or "").strip()
            if not food_code or not food_name:
                skipped += 1
                continue
            cursor = connection.execute(
                "INSERT OR IGNORE INTO foods VALUES ("
                + ", ".join("?" for _ in range(17))
                + ")",
                (
                    food_code,
                    food_name,
                    normalize_lookup_text(food_name),
                    str(row.get("food_group") or "USDA FoodData Central"),
                    float(row.get("serving_size_g") or 100),
                    *(_float_or_none(row.get(field)) for field in NUTRIENT_FIELDS),
                    usda_source.source_id,
                    row.get("notes"),
                ),
            )
            if cursor.rowcount == 1:
                usda_count += 1
            else:
                skipped += 1

        connection.execute("PRAGMA user_version = 1")
        connection.commit()
    finally:
        connection.close()

    os.replace(temporary, target)
    with FoodDatabaseRepository.from_path(target) as repository:
        food_total = repository._connection.execute("SELECT COUNT(*) FROM foods").fetchone()[0]
        source_total = repository._connection.execute(
            "SELECT COUNT(*) FROM food_sources"
        ).fetchone()[0]
    return DatabaseBuildReport(
        database_path=target,
        sources=int(source_total),
        foods=int(food_total),
        legacy_rows=legacy_count,
        usda_rows=usda_count,
        skipped_rows=skipped,
    )
