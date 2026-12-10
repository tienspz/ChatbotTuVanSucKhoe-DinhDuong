from collections.abc import Sequence

from pydantic import BaseModel, ConfigDict

from app.services.nutrition.models import FoodRecord
from app.services.structured.models import StructuredSourceMetadata
from app.services.structured.normalization import normalize_lookup_text


class AmbiguousFoodError(ValueError):
    """Raised when an exact normalized name maps to multiple foods."""


class FoodLookupResult(BaseModel):
    """One exact food record plus citation-ready source metadata."""

    model_config = ConfigDict(frozen=True)

    food: FoodRecord
    source: StructuredSourceMetadata | None = None


class NutritionLookupService:
    """Deterministic exact lookup over validated food composition records."""

    def __init__(
        self,
        records: Sequence[FoodRecord] = (),
        *,
        source: StructuredSourceMetadata | None = None,
    ) -> None:
        if records and source is None:
            raise ValueError("Source metadata is required for non-empty nutrition records")
        if source is not None and any(
            record.source_document_id != source.document_id for record in records
        ):
            raise ValueError("Nutrition records and source metadata do not match")
        self._source = source
        self._records = tuple(records)
        self._by_code = {
            normalize_lookup_text(record.food_code): record for record in records
        }
        self._by_name: dict[str, list[FoodRecord]] = {}
        for record in records:
            normalized_name = normalize_lookup_text(record.food_name)
            self._by_name.setdefault(normalized_name, []).append(record)

    @property
    def food_names(self) -> tuple[str, ...]:
        return tuple(record.food_name for record in self._records)

    def find_by_code(self, food_code: str) -> FoodLookupResult | None:
        record = self._by_code.get(normalize_lookup_text(food_code))
        return self._result(record)

    def find_by_name(self, food_name: str) -> FoodLookupResult | None:
        matches = self._by_name.get(normalize_lookup_text(food_name), [])
        if len(matches) > 1:
            raise AmbiguousFoodError(
                f"Multiple foods have normalized name '{food_name}'"
            )
        return self._result(matches[0] if matches else None)

    def find_in_query(self, query: str) -> FoodLookupResult | None:
        """Find a code or the longest complete normalized food name in a query."""
        normalized_query = normalize_lookup_text(query)
        for code, record in self._by_code.items():
            if re_contains_token_sequence(normalized_query, code):
                return self._result(record)
        candidates = [
            (normalized_name, records[0])
            for normalized_name, records in self._by_name.items()
            if len(records) == 1
            and re_contains_token_sequence(normalized_query, normalized_name)
        ]
        if not candidates:
            return None
        _, record = max(candidates, key=lambda item: len(item[0]))
        return self._result(record)

    def _result(self, record: FoodRecord | None) -> FoodLookupResult | None:
        if record is None:
            return None
        return FoodLookupResult(food=record, source=self._source)


def re_contains_token_sequence(text: str, candidate: str) -> bool:
    """Match a normalized phrase without allowing partial alphanumeric tokens."""
    padded_text = f" {text} "
    return f" {candidate} " in padded_text
