import re
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any, Sequence

from pydantic import BaseModel, ConfigDict

from app.services.bmi.service import BmiClassificationService
from app.services.nutrition.service import NutritionLookupService
from app.services.routing.models import QueryRoute
from app.services.routing.service import DeterministicQueryRouter, resolve_contextual_query
from app.services.structured.database import NUTRIENT_ALIASES
from app.services.structured.models import StructuredSourceMetadata
from app.services.structured.normalization import normalize_lookup_text
from app.services.structured.tools import FoodDatabaseTools, FoodToolOutcome


BMI_VALUE_PATTERN = re.compile(
    r"\bbmi\b\s*(?:của tôi\s*)?(?:là|la|bằng|bang|:|=)?\s*"
    r"(\d{1,3}(?:[.,]\d+)?)",
    re.IGNORECASE,
)
BODY_MASS_INDEX_VALUE_PATTERN = re.compile(
    r"chỉ số khối cơ thể\s*(?:là|la|bằng|bang|:|=)?\s*"
    r"(\d{1,3}(?:[.,]\d+)?)",
    re.IGNORECASE,
)
WEIGHT_KG_PATTERN = re.compile(
    r"(\d{2,3}(?:[.,]\d+)?)\s*(?:kg|kilogram)\b",
    re.IGNORECASE,
)
WEIGHT_LABEL_PATTERN = re.compile(
    r"(?:cân nặng|can nang)\s*(?:là|la|:|=)?\s*(\d{2,3}(?:[.,]\d+)?)",
    re.IGNORECASE,
)
HEIGHT_CM_PATTERN = re.compile(
    r"(\d{3}(?:[.,]\d+)?)\s*cm\b",
    re.IGNORECASE,
)
HEIGHT_M_PATTERN = re.compile(
    r"(\d(?:[.,]\d{1,2})?)\s*m\b",
    re.IGNORECASE,
)
FOOD_CODE_PATTERN = re.compile(r"\bF\d{3,4}\b", re.IGNORECASE)


class StructuredQueryResult(BaseModel):
    """Machine-readable routing and optional structured lookup output."""

    model_config = ConfigDict(frozen=True)

    route: QueryRoute
    reason: str
    normalized_query: str
    data: dict[str, Any] | None = None
    sources: tuple[StructuredSourceMetadata, ...] = ()
    tool_used: bool = False


class StructuredHealthQueryService:
    """Route a query and execute only deterministic nutrition/BMI branches."""

    def __init__(
        self,
        *,
        router: DeterministicQueryRouter,
        nutrition: NutritionLookupService,
        bmi: BmiClassificationService,
        database_tools: FoodDatabaseTools | None = None,
    ) -> None:
        self._router = router
        self._nutrition = nutrition
        self._bmi = bmi
        self._database_tools = database_tools

    @property
    def known_food_names(self) -> tuple[str, ...]:
        names = list(self._nutrition.food_names)
        if self._database_tools is not None:
            names.extend(self._database_tools.repository.all_names)
        return tuple(dict.fromkeys(names))

    def query(self, query: str, history: Sequence[object] = ()) -> StructuredQueryResult:
        known_foods = self.known_food_names
        effective_query = (
            resolve_contextual_query(
                query,
                history,
                known_foods=known_foods,
            )
            if history
            else query
        )

        database_outcome = self._database_intent(effective_query)
        if database_outcome is not None:
            return StructuredQueryResult(
                route=QueryRoute.STRUCTURED_NUTRITION,
                reason=f"database_tool:{database_outcome.tool}",
                normalized_query=normalize_lookup_text(effective_query),
                data=database_outcome.data if database_outcome.ok else None,
                sources=database_outcome.sources if database_outcome.ok else (),
                tool_used=database_outcome.ok,
            )

        routing = self._router.route(effective_query)
        if routing.route == QueryRoute.STRUCTURED_NUTRITION:
            database_lookup = self._database_lookup(effective_query)
            if database_lookup is not None:
                return StructuredQueryResult(
                    **routing.model_dump(),
                    data=database_lookup.data if database_lookup.ok else None,
                    sources=(
                        database_lookup.sources if database_lookup.ok else ()
                    ),
                    tool_used=database_lookup.ok,
                )
            lookup = self._nutrition.find_in_query(effective_query)
            return StructuredQueryResult(
                **routing.model_dump(),
                data=lookup.food.model_dump(mode="json") if lookup else None,
                sources=(
                    (lookup.source,)
                    if lookup and lookup.source is not None
                    else ()
                ),
            )
        if routing.route == QueryRoute.STRUCTURED_BMI:
            bmi_value = _extract_bmi_value(effective_query)
            computed_value = None
            if bmi_value is None:
                computed_value = _compute_bmi_from_measurements(effective_query)
                bmi_value = computed_value
            if bmi_value is not None:
                lookup = self._bmi.classify(bmi_value)
                if lookup is None:
                    return StructuredQueryResult(**routing.model_dump())
                data = lookup.classification.model_dump(mode="json")
                data["bmi"] = _bmi_text(bmi_value)
                data["measured_from"] = (
                    "cân nặng và chiều cao"
                    if computed_value is not None
                    else "chỉ số BMI"
                )
                return StructuredQueryResult(
                    **routing.model_dump(),
                    data=data,
                    sources=(
                        (lookup.source,)
                        if lookup.source is not None
                        else ()
                    ),
                )
            ranges = self._bmi.all_ranges()
            if ranges is None:
                return StructuredQueryResult(**routing.model_dump())
            return StructuredQueryResult(
                **routing.model_dump(),
                data={
                    "bmi_ranges": [
                        item.model_dump(mode="json") for item in ranges.ranges
                    ]
                },
                sources=((ranges.source,) if ranges.source is not None else ()),
            )
        return StructuredQueryResult(**routing.model_dump())

    def _database_intent(self, query: str) -> FoodToolOutcome | None:
        """Run deterministic DB tools for comparison and nutrient-ranking questions."""
        if self._database_tools is None:
            return None
        normalized = normalize_lookup_text(query)
        if _looks_like_comparison(normalized):
            pair = _extract_food_pair(query, self._database_tools)
            if pair is not None:
                nutrient = _extract_nutrient(normalized) or "energy"
                return self._database_tools.compare_foods(*pair, nutrient)
        if _looks_like_rich_search(normalized):
            nutrient = _extract_nutrient(normalized)
            if nutrient is not None:
                direction = "low" if _mentions_lowest(normalized) else "high"
                return self._database_tools.find_foods_rich_in(
                    nutrient,
                    direction=direction,
                    limit=_extract_limit(normalized),
                )
        return None

    def _database_lookup(self, query: str) -> FoodToolOutcome | None:
        """Look up a food name/code in SQLite before falling back to CSV records."""
        if self._database_tools is None:
            return None
        repository = self._database_tools.repository
        names = repository.match_names(query)
        candidate = names[0] if names else None
        if candidate is None:
            code_match = FOOD_CODE_PATTERN.search(query)
            candidate = code_match.group(0) if code_match else None
        if candidate is None:
            return None
        outcome = self._database_tools.lookup_food(
            candidate, serving_size_g=_extract_serving_size(query)
        )
        return outcome if outcome.ok else None


def _looks_like_comparison(normalized: str) -> bool:
    return any(
        marker in normalized
        for marker in (
            "so sanh",
            "compare",
            "khac nhau",
            "nhieu hon",
            "it hon",
            " vs ",
            "versus",
        )
    )


def _looks_like_rich_search(normalized: str) -> bool:
    if any(
        marker in normalized
        for marker in (
            "giau",
            "nhieu nhat",
            "cao nhat",
            "it nhat",
            "thap nhat",
            "rich in",
            "highest",
            "lowest",
            "top ",
        )
    ):
        return True
    if _extract_nutrient(normalized) is not None and _mentions_lowest(normalized):
        return True
    return (
        any(
            phrase in normalized
            for phrase in ("thuc pham nao", "mon nao", "loai nao", "nguon nao")
        )
        and any(word in normalized for word in ("nhieu", "chua", "co nhieu"))
    )


def _mentions_lowest(normalized: str) -> bool:
    if any(
        marker in normalized
        for marker in ("it nhat", "thap nhat", "lowest", "it hon", "thap hon")
    ):
        return True
    # Vietnamese often splits the nutrient: "ít natri nhất" / "thấp canxi nhất".
    return re.search(r"\b(?:it|thap)\s+[a-z0-9_]+\s+nhat\b", normalized) is not None


def _extract_nutrient(normalized: str) -> str | None:
    padded = f" {normalized} "
    for alias in sorted(NUTRIENT_ALIASES, key=len, reverse=True):
        if f" {alias} " in padded:
            return NUTRIENT_ALIASES[alias]
    return None


def _extract_limit(normalized: str) -> int:
    match = re.search(r"\btop\s*(\d{1,2})\b", normalized)
    if match is None:
        match = re.search(r"\b(\d{1,2})\s*(?:thuc pham|loai thuc pham|mon)\b", normalized)
    if match is None:
        return 5
    return max(1, min(int(match.group(1)), 20))


def _extract_serving_size(query: str) -> float:
    match = re.search(r"(\d{1,4}(?:[.,]\d+)?)\s*g\b", query, re.IGNORECASE)
    if match is None:
        return 100.0
    try:
        value = float(match.group(1).replace(",", "."))
    except ValueError:
        return 100.0
    return value if 1 <= value <= 5000 else 100.0


def _extract_food_pair(
    query: str, tools: FoodDatabaseTools
) -> tuple[str, str] | None:
    repository = tools.repository
    names = repository.match_names(query)
    if len(names) >= 2:
        return names[0], names[1]
    parts = re.split(
        r"\b(?:va|voi|vs|versus|and|so voi)\b", query, flags=re.IGNORECASE
    )
    found: list[str] = []
    seen_codes: set[str] = set()
    for part in parts[:4]:
        matches = repository.lookup(part, limit=1)
        if not matches or matches[0].food_code in seen_codes:
            continue
        seen_codes.add(matches[0].food_code)
        found.append(matches[0].food_name)
    if len(found) >= 2:
        return found[0], found[1]
    return None


def _extract_bmi_value(query: str) -> Decimal | None:
    match = BMI_VALUE_PATTERN.search(query) or BODY_MASS_INDEX_VALUE_PATTERN.search(
        query
    )
    if match is None:
        return None
    value = _to_decimal(match.group(1))
    if value is None or not Decimal("5") <= value <= Decimal("80"):
        return None
    return value


def _compute_bmi_from_measurements(query: str) -> Decimal | None:
    weight = _extract_weight_kg(query)
    height = _extract_height_m(query)
    if weight is None or height is None:
        return None
    if not Decimal("20") <= weight <= Decimal("300"):
        return None
    if not Decimal("1.0") <= height <= Decimal("2.5"):
        return None
    return (weight / (height * height)).quantize(
        Decimal("0.1"), rounding=ROUND_HALF_UP
    )


def _extract_weight_kg(query: str) -> Decimal | None:
    match = WEIGHT_KG_PATTERN.search(query) or WEIGHT_LABEL_PATTERN.search(query)
    return _to_decimal(match.group(1)) if match else None


def _extract_height_m(query: str) -> Decimal | None:
    centimetres = HEIGHT_CM_PATTERN.search(query)
    if centimetres is not None:
        value = _to_decimal(centimetres.group(1))
        return value / Decimal("100") if value is not None else None
    metres = HEIGHT_M_PATTERN.search(query)
    return _to_decimal(metres.group(1)) if metres else None


def _to_decimal(value: str) -> Decimal | None:
    try:
        parsed = Decimal(value.strip().replace(",", "."))
    except InvalidOperation:
        return None
    return parsed if parsed.is_finite() else None


def _bmi_text(value: Decimal) -> str:
    return str(value.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))
