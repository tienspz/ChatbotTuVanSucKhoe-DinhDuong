from collections.abc import Sequence
from decimal import Decimal, InvalidOperation

from pydantic import BaseModel, ConfigDict

from app.services.bmi.models import BmiClassificationRecord
from app.services.structured.models import StructuredSourceMetadata


class BmiLookupResult(BaseModel):
    """One matching BMI category plus citation-ready source metadata."""

    model_config = ConfigDict(frozen=True)

    classification: BmiClassificationRecord
    source: StructuredSourceMetadata | None = None


class BmiRangeListResult(BaseModel):
    """Every configured BMI category plus citation-ready source metadata."""

    model_config = ConfigDict(frozen=True)

    ranges: tuple[BmiClassificationRecord, ...]
    source: StructuredSourceMetadata | None = None


class BmiClassificationService:
    """Deterministic BMI classification over validated table rows."""

    def __init__(
        self,
        records: Sequence[BmiClassificationRecord] = (),
        *,
        source: StructuredSourceMetadata | None = None,
    ) -> None:
        if records and source is None:
            raise ValueError("Source metadata is required for non-empty BMI records")
        if source is not None and any(
            record.source_document_id != source.document_id for record in records
        ):
            raise ValueError("BMI records and source metadata do not match")
        self._source = source
        self._records = tuple(sorted(records, key=lambda record: record.bmi_min))

    def classify(
        self,
        bmi: Decimal | int | float | str,
    ) -> BmiLookupResult | None:
        try:
            value = _to_decimal(bmi)
        except ValueError:
            return None
        if value < 0:
            return None
        for record in self._records:
            if record.bmi_max is None:
                if value >= record.bmi_min:
                    return BmiLookupResult(classification=record, source=self._source)
            elif record.bmi_min <= value < record.bmi_max:
                return BmiLookupResult(classification=record, source=self._source)
        return None

    def all_ranges(self) -> BmiRangeListResult | None:
        if not self._records:
            return None
        return BmiRangeListResult(ranges=self._records, source=self._source)


def _to_decimal(value: Decimal | int | float | str) -> Decimal:
    normalized = str(value).strip().replace(",", ".")
    try:
        parsed = Decimal(normalized)
    except InvalidOperation as exc:
        raise ValueError(f"Invalid BMI value: {value!r}") from exc
    if not parsed.is_finite():
        raise ValueError(f"Invalid BMI value: {value!r}")
    return parsed
