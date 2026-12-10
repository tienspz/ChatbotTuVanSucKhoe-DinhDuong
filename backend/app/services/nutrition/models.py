from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field


class FoodRecord(BaseModel):
    """One validated food row; nutrients are measured per 100 g."""

    model_config = ConfigDict(frozen=True)

    sequence_number: int = Field(ge=1)
    food_code: str = Field(min_length=1)
    food_name: str = Field(min_length=1)
    food_group: str = Field(min_length=1)
    serving_size_g: int = Field(default=100, gt=0)
    energy_kcal: Decimal | None = Field(default=None, ge=0)
    protein_g: Decimal | None = Field(default=None, ge=0)
    carbohydrate_g: Decimal | None = Field(default=None, ge=0)
    fat_g: Decimal | None = Field(default=None, ge=0)
    fiber_g: Decimal | None = Field(default=None, ge=0)
    sugar_g: Decimal | None = Field(default=None, ge=0)
    sodium_mg: Decimal | None = Field(default=None, ge=0)
    calcium_mg: Decimal | None = Field(default=None, ge=0)
    iron_mg: Decimal | None = Field(default=None, ge=0)
    vitamin_c_mg: Decimal | None = Field(default=None, ge=0)
    notes: str | None = None
    source_document_id: str = Field(min_length=1)
