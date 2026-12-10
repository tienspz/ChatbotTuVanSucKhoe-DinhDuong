import json
from collections import Counter
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from app.services.routing.models import QueryRoute


class RoutingEvaluationDatasetError(ValueError):
    """Raised when a routing evaluation dataset is invalid."""


class RoutingEvaluationQuestion(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str = Field(min_length=1)
    question: str = Field(min_length=1)
    expected_route: QueryRoute


class RoutingEvaluationDataset(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    schema_version: int = Field(ge=1)
    name: str = Field(min_length=1)
    description: str = Field(min_length=1)
    questions: tuple[RoutingEvaluationQuestion, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_unique_ids(self) -> "RoutingEvaluationDataset":
        identifiers = [question.id.casefold() for question in self.questions]
        if len(identifiers) != len(set(identifiers)):
            raise ValueError("routing evaluation question ids must be unique")
        return self


def load_routing_evaluation_dataset(path: Path) -> RoutingEvaluationDataset:
    try:
        payload = json.loads(path.read_text(encoding="utf-8-sig"))
        return RoutingEvaluationDataset.model_validate(payload)
    except (OSError, json.JSONDecodeError, ValidationError) as exc:
        raise RoutingEvaluationDatasetError(
            f"Invalid routing evaluation dataset '{path}': {exc}"
        ) from exc


def calculate_routing_metrics(results: list[dict[str, Any]]) -> dict[str, Any]:
    if not results:
        raise ValueError("At least one routing result is required")
    correct_count = sum(bool(result["correct"]) for result in results)
    route_values = [route.value for route in QueryRoute]
    confusion = {
        expected: {actual: 0 for actual in route_values} for expected in route_values
    }
    for result in results:
        confusion[str(result["expected_route"])][str(result["actual_route"])] += 1
    return {
        "total_questions": len(results),
        "correct_routes": correct_count,
        "incorrect_routes": len(results) - correct_count,
        "routing_accuracy": round(correct_count / len(results), 6),
        "expected_route_distribution": dict(
            sorted(Counter(str(item["expected_route"]) for item in results).items())
        ),
        "confusion_by_expected_route": confusion,
    }
