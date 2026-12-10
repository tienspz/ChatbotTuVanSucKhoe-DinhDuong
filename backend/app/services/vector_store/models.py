from pydantic import BaseModel, ConfigDict, Field


MetadataValue = str | int | float | bool


class VectorSearchResult(BaseModel):
    """One result returned by a vector similarity search."""

    model_config = ConfigDict(frozen=True)

    chunk_id: str
    text: str
    distance: float = Field(ge=0.0)
    relevance_score: float
    metadata: dict[str, MetadataValue]
