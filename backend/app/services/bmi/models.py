from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field


class BmiClassificationRecord(BaseModel):
    """One BMI category with a min-inclusive and max-exclusive range."""

    model_config = ConfigDict(frozen=True)

    sequence_number: int = Field(ge=1)
    category: str = Field(min_length=1)
    bmi_min: Decimal = Field(ge=0)
    bmi_max: Decimal | None = Field(default=None, gt=0)
    risk_level: str = Field(min_length=1)
    advice: str = Field(min_length=1)
    source_document_id: str = Field(min_length=1)
