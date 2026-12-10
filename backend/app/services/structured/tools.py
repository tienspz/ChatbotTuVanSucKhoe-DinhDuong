"""LangChain tools backed by the read-only SQLite food database.

The tools never invent numbers: every value comes from the database and carries
its unit, serving basis and source metadata.  They are exposed to a LangChain
model through ``StructuredTool`` but the deterministic router may also call the
methods directly, which is what the application does today.
"""

from __future__ import annotations

from typing import Any, Literal

from langchain_core.tools import StructuredTool
from pydantic import BaseModel, ConfigDict, Field

from app.services.structured.database import (
    NUTRIENTS,
    ComparisonResult,
    FoodDatabaseError,
    FoodDatabaseRepository,
    FoodItem,
    UnknownNutrientError,
    resolve_nutrient,
)
from app.services.structured.models import StructuredSourceMetadata

TOOL_LOOKUP = "lookup_food"
TOOL_COMPARE = "compare_foods"
TOOL_RICH = "find_foods_rich_in"


class FoodLookupInput(BaseModel):
    food: str = Field(
        min_length=1,
        description="Tên thực phẩm tiếng Việt hoặc mã thực phẩm (ví dụ: 'Gạo tẻ', 'F001').",
    )
    serving_size_g: float = Field(
        default=100,
        gt=0,
        le=5000,
        description="Khối lượng khẩu phần tính bằng gam. Mặc định 100 g.",
    )


class FoodComparisonInput(BaseModel):
    food_a: str = Field(min_length=1, description="Tên hoặc mã thực phẩm thứ nhất.")
    food_b: str = Field(min_length=1, description="Tên hoặc mã thực phẩm thứ hai.")
    nutrient: str = Field(
        default="energy",
        description=(
            "Chất dinh dưỡng cần so sánh: energy, protein, carbohydrate, fat, "
            "fiber, sugar, sodium, calcium, iron hoặc vitamin_c."
        ),
    )


class FoodRichInput(BaseModel):
    nutrient: str = Field(
        min_length=1,
        description="Chất dinh dưỡng cần xếp hạng (energy, protein, fiber, ...).",
    )
    direction: Literal["high", "low"] = Field(
        default="high",
        description="'high' để tìm thực phẩm giàu nhất, 'low' để tìm thực phẩm ít nhất.",
    )
    limit: int = Field(default=5, ge=1, le=20, description="Số thực phẩm trả về.")


class FoodToolOutcome(BaseModel):
    """Deterministic result of one database tool call."""

    model_config = ConfigDict(frozen=True)

    tool: str
    ok: bool
    content: str
    data: dict[str, Any]
    sources: tuple[StructuredSourceMetadata, ...] = ()
    error: str | None = None


def _number(value: float | None) -> str:
    if value is None:
        return "không có dữ liệu"
    rounded = round(float(value), 2)
    if rounded == int(rounded):
        return str(int(rounded))
    return f"{rounded:.2f}".rstrip("0").rstrip(".")


def _scaled(value: float | None, factor: float) -> float | None:
    if value is None:
        return None
    return round(float(value) * factor, 4)


def _nutrients_per_serving(item: FoodItem, serving_size_g: float) -> dict[str, float | None]:
    factor = serving_size_g / 100
    return {
        definition.field: _scaled(item.nutrient_value(definition.field), factor)
        for definition in NUTRIENTS.values()
    }


def _nutrient_sentence(values: dict[str, float | None]) -> str:
    parts: list[str] = []
    for key, label, unit in (
        ("energy_kcal", "năng lượng", "kcal"),
        ("protein_g", "đạm", "g"),
        ("carbohydrate_g", "carbohydrate", "g"),
        ("fat_g", "chất béo", "g"),
        ("fiber_g", "chất xơ", "g"),
        ("sugar_g", "đường", "g"),
        ("sodium_mg", "natri", "mg"),
        ("calcium_mg", "canxi", "mg"),
        ("iron_mg", "sắt", "mg"),
        ("vitamin_c_mg", "vitamin C", "mg"),
    ):
        value = values.get(key)
        if value is not None:
            parts.append(f"{_number(value)} {unit} {label}")
    if not parts:
        return "không có số liệu dinh dưỡng."
    return "cung cấp " + ", ".join(parts) + "."


class FoodDatabaseTools:
    """Deterministic operations over one opened food database."""

    def __init__(self, repository: FoodDatabaseRepository) -> None:
        self._repository = repository

    @property
    def repository(self) -> FoodDatabaseRepository:
        return self._repository

    # -- deterministic API -------------------------------------------------
    def lookup_food(
        self,
        food: str,
        serving_size_g: float = 100,
    ) -> FoodToolOutcome:
        try:
            item = self._repository.get(food)
        except FoodDatabaseError as exc:
            return self._failure(TOOL_LOOKUP, str(exc), food=food)
        values = _nutrients_per_serving(item, serving_size_g)
        source_sentence = (
            f" Nguồn: {item.source_id}; số liệu gốc tính trên 100 g."
            if item.serving_size_g == 100
            else f" Nguồn: {item.source_id}."
        )
        content = (
            f"{_number(serving_size_g)} g {item.food_name} ({item.food_code}): "
            + _nutrient_sentence(values)
            + source_sentence
        )
        return FoodToolOutcome(
            tool=TOOL_LOOKUP,
            ok=True,
            content=content,
            data={
                "kind": "food_lookup",
                "food_code": item.food_code,
                "food_name": item.food_name,
                "food_group": item.food_group,
                "serving_size_g": serving_size_g,
                "basis": "per_100_g",
                "source_id": item.source_id,
                "nutrients": values,
            },
            sources=self._repository.sources_for((item,)),
        )

    def compare_foods(
        self,
        food_a: str,
        food_b: str,
        nutrient: str = "energy",
    ) -> FoodToolOutcome:
        try:
            comparison = self._repository.compare(food_a, food_b, nutrient)
        except (FoodDatabaseError, UnknownNutrientError) as exc:
            return self._failure(
                TOOL_COMPARE,
                str(exc),
                food_a=food_a,
                food_b=food_b,
                nutrient=nutrient,
            )
        content = _comparison_sentence(comparison)
        return FoodToolOutcome(
            tool=TOOL_COMPARE,
            ok=True,
            content=content,
            data={
                "kind": "comparison",
                "nutrient": comparison.nutrient,
                "label": comparison.label,
                "unit": comparison.unit,
                "basis": "per_100_g",
                "food_a": comparison.food_a.to_food_dict(),
                "food_b": comparison.food_b.to_food_dict(),
                "value_a": comparison.value_a,
                "value_b": comparison.value_b,
                "difference": comparison.difference,
                "higher": comparison.higher,
                "lower": comparison.lower,
                "missing": list(comparison.missing),
            },
            sources=self._repository.sources_for(
                (comparison.food_a, comparison.food_b)
            ),
        )

    def find_foods_rich_in(
        self,
        nutrient: str,
        direction: Literal["high", "low"] = "high",
        limit: int = 5,
    ) -> FoodToolOutcome:
        try:
            canonical, definition = resolve_nutrient(nutrient)
            items = self._repository.find_rich(
                canonical, direction=direction, limit=limit
            )
        except (FoodDatabaseError, UnknownNutrientError) as exc:
            return self._failure(
                TOOL_RICH,
                str(exc),
                nutrient=nutrient,
                direction=direction,
            )
        if not items:
            return self._failure(
                TOOL_RICH,
                f"Không có thực phẩm nào trong cơ sở dữ liệu có số liệu {definition.label}.",
                nutrient=canonical,
                direction=direction,
            )
        ranked = [
            {
                "rank": index,
                "food_code": item.food_code,
                "food_name": item.food_name,
                "value": item.nutrient_value(definition.field),
                "unit": definition.unit,
            }
            for index, item in enumerate(items, start=1)
        ]
        order_label = "giàu nhất" if direction == "high" else "ít nhất"
        listing = "; ".join(
            f"{row['rank']}. {row['food_name']} ({_number(row['value'])} {row['unit']})"
            for row in ranked
        )
        return FoodToolOutcome(
            tool=TOOL_RICH,
            ok=True,
            content=(
                f"Thực phẩm {order_label} về {definition.label} "
                f"(trên 100 g, dữ liệu hiện có): {listing}."
            ),
            data={
                "kind": "ranked_foods",
                "nutrient": canonical,
                "label": definition.label,
                "unit": definition.unit,
                "basis": "per_100_g",
                "direction": direction,
                "foods": ranked,
            },
            sources=self._repository.sources_for(items),
        )

    # -- LangChain adapters ------------------------------------------------
    def as_langchain_tools(self) -> tuple[StructuredTool, ...]:
        return (
            StructuredTool.from_function(
                func=self._langchain_lookup,
                name=TOOL_LOOKUP,
                description=(
                    "Tra cứu calo và thành phần dinh dưỡng của một thực phẩm theo "
                    "khẩu phần gam. Chỉ dùng cho số liệu; không tự suy đoán."
                ),
                args_schema=FoodLookupInput,
                response_format="content_and_artifact",
            ),
            StructuredTool.from_function(
                func=self._langchain_compare,
                name=TOOL_COMPARE,
                description=(
                    "So sánh một chất dinh dưỡng giữa hai thực phẩm trong cơ sở dữ liệu."
                ),
                args_schema=FoodComparisonInput,
                response_format="content_and_artifact",
            ),
            StructuredTool.from_function(
                func=self._langchain_rich,
                name=TOOL_RICH,
                description=(
                    "Tìm các thực phẩm giàu nhất hoặc ít nhất một chất dinh dưỡng "
                    "trong cơ sở dữ liệu."
                ),
                args_schema=FoodRichInput,
                response_format="content_and_artifact",
            ),
        )

    def _langchain_lookup(self, food: str, serving_size_g: float = 100) -> tuple[str, dict[str, Any]]:
        return _langchain_outcome(self.lookup_food(food, serving_size_g))

    def _langchain_compare(self, food_a: str, food_b: str, nutrient: str = "energy") -> tuple[str, dict[str, Any]]:
        return _langchain_outcome(self.compare_foods(food_a, food_b, nutrient))

    def _langchain_rich(
        self,
        nutrient: str,
        direction: Literal["high", "low"] = "high",
        limit: int = 5,
    ) -> tuple[str, dict[str, Any]]:
        return _langchain_outcome(self.find_foods_rich_in(nutrient, direction, limit))

    @staticmethod
    def _failure(tool: str, message: str, **arguments: object) -> FoodToolOutcome:
        return FoodToolOutcome(
            tool=tool,
            ok=False,
            content=f"Không thể tra cứu: {message}",
            data={"kind": "error", "tool": tool, "arguments": arguments},
            error=message,
        )


def _langchain_outcome(outcome: FoodToolOutcome) -> tuple[str, dict[str, Any]]:
    return outcome.content, outcome.model_dump(mode="json")


def _comparison_sentence(comparison: ComparisonResult) -> str:
    first = comparison.food_a.food_name
    second = comparison.food_b.food_name
    unit = comparison.unit
    if comparison.value_a is None or comparison.value_b is None:
        missing = ", ".join(comparison.missing) if comparison.missing else "một thực phẩm"
        available = []
        if comparison.value_a is not None:
            available.append(f"{first}: {_number(comparison.value_a)} {unit}")
        if comparison.value_b is not None:
            available.append(f"{second}: {_number(comparison.value_b)} {unit}")
        detail = f" ({'; '.join(available)})" if available else ""
        return (
            f"Thiếu số liệu {comparison.label} cho {missing}{detail}; "
            "không thể so sánh đầy đủ."
        )

    prefix = (
        f"So sánh {comparison.label} trên 100 g: "
        f"{first} có {_number(comparison.value_a)} {unit}, "
        f"{second} có {_number(comparison.value_b)} {unit}."
    )
    if comparison.difference is None or comparison.higher is None:
        return prefix + " Hai thực phẩm có cùng giá trị."
    return (
        f"{prefix} Chênh lệch {_number(comparison.difference)} {unit}; "
        f"{comparison.higher} cao hơn {comparison.lower}."
    )
