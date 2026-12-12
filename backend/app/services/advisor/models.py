from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.services.routing.models import QueryRoute


class EvidenceType(StrEnum):
    STRUCTURED_NUTRITION = "structured_nutrition"
    STRUCTURED_BMI = "structured_bmi"
    RAG_CHUNK = "rag_chunk"


class EvidenceItem(BaseModel):
    """One normalized evidence item; unavailable metadata remains null."""

    model_config = ConfigDict(frozen=True)

    content: str = Field(min_length=1)
    evidence_type: EvidenceType
    document_id: str | None = None
    title: str | None = None
    page_number: int | None = None
    page_end: int | None = None
    source_url: str | None = None
    provenance_type: str | None = None
    publisher: str | None = None
    issuer: str | None = None
    year: str | None = None
    audience: str | None = None
    region: str | None = None
    version: str | None = None
    effective_date: str | None = None
    relevance_score: float | None = None
    rerank_score: float | None = None
    structured_fields: dict[str, Any] | None = None


class SourceCitation(BaseModel):
    """Citation-safe source metadata returned to service callers."""

    model_config = ConfigDict(frozen=True)

    document_id: str | None = None
    title: str | None = None
    page_number: int | None = None
    page_end: int | None = None
    source_url: str | None = None
    provenance_type: str | None = None
    publisher: str | None = None
    issuer: str | None = None
    year: str | None = None
    audience: str | None = None
    region: str | None = None
    version: str | None = None
    effective_date: str | None = None


class AdvisorDebugMetadata(BaseModel):
    model_config = ConfigDict(frozen=True)

    route_reason: str
    retrieval_scores: tuple[float, ...] = ()
    sufficiency_reason: str | None = None


class AdvisorAnswer(BaseModel):
    """Provider-independent result of one stateless advising request."""

    model_config = ConfigDict(frozen=True)

    answer: str = Field(min_length=1)
    route: QueryRoute
    sources: tuple[SourceCitation, ...] = ()
    evidence_count: int = Field(ge=0)
    policy_group: str | None = None
    risk_level: str | None = None
    disclaimer: str | None = None
    tool_used: bool = False
    debug: AdvisorDebugMetadata | None = None
