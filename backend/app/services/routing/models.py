from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


class QueryRoute(StrEnum):
    STRUCTURED_NUTRITION = "STRUCTURED_NUTRITION"
    STRUCTURED_BMI = "STRUCTURED_BMI"
    RAG_HEALTH = "RAG_HEALTH"
    CONVERSATION_CONTEXT = "CONVERSATION_CONTEXT"
    UNKNOWN = "UNKNOWN"


class RoutingResult(BaseModel):
    """Explainable route decision without fabricated probability values."""

    model_config = ConfigDict(frozen=True)

    route: QueryRoute
    reason: str = Field(min_length=1)
    normalized_query: str
