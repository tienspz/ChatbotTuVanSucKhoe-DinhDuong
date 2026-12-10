from pydantic import BaseModel, ConfigDict


class StructuredSourceMetadata(BaseModel):
    """Citation-ready manifest fields shared by structured lookup results."""

    model_config = ConfigDict(frozen=True)

    document_id: str
    title: str
    source_url: str | None = None
    publisher: str | None = None
    audience: str | None = None
    region: str | None = None
    version: str | None = None
    effective_date: str | None = None
    provenance_type: str
