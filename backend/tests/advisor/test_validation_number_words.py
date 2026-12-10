from app.services.advisor.models import EvidenceItem, EvidenceType
from app.services.advisor.validation import unsupported_concrete_values


def test_digit_is_supported_when_evidence_spells_number_with_unit() -> None:
    evidence = (
        EvidenceItem(
            content="Có thể chia thành 30 phút mỗi ngày, năm ngày một tuần.",
            evidence_type=EvidenceType.RAG_CHUNK,
            document_id="physical-activity",
        ),
    )

    assert unsupported_concrete_values(
        "Vận động 5 ngày mỗi tuần [Nguồn 1].", evidence
    ) == ()
