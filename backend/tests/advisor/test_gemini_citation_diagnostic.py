import pytest

from app.services.advisor.errors import CitationValidationError
from app.services.advisor.models import EvidenceItem, EvidenceType
from app.services.advisor.prompts import SYSTEM_PROMPT
from app.services.advisor.validation import validate_rag_answer
from app.services.evaluation.gemini import citation_diagnostic


def evidence():
    return tuple(EvidenceItem(
        content="Điểm đạt từ 5,0 điểm trên thang 10.",
        evidence_type=EvidenceType.RAG_CHUNK, document_id=f"regulation-{index}",
    ) for index in (1, 2))


def test_reproduced_grouped_citations_stay_rejected():
    answer = "Điểm đạt từ 5,0 điểm trên thang 10 [Nguồn 1, Nguồn 2]."
    with pytest.raises(CitationValidationError):
        validate_rag_answer(answer, evidence())
    result = citation_diagnostic(answer, evidence())
    assert result["citation_category"] == "B_malformed_marker"
    assert result["exact_citation_markers"] == []
    assert result["raw_final_answer"] == answer


def test_separate_markers_are_valid_without_rewriting():
    answer = "Điểm đạt từ 5,0 điểm trên thang 10 [Nguồn 1] [Nguồn 2]."
    validate_rag_answer(answer, evidence())
    assert citation_diagnostic(answer, evidence())["citation_category"] is None


def test_diagnostic_reports_value_cited_to_the_wrong_source():
    sources = (
        EvidenceItem(
            content="Yến mạch cung cấp 10 g chất xơ.",
            evidence_type=EvidenceType.RAG_CHUNK,
            document_id="oats",
        ),
        EvidenceItem(
            content="Chỉ số BMI từ 25 trở lên được xem là thừa cân.",
            evidence_type=EvidenceType.RAG_CHUNK,
            document_id="bmi",
        ),
    )

    result = citation_diagnostic(
        "Chỉ số BMI từ 25 trở lên được xem là thừa cân [Nguồn 1].",
        sources,
    )

    assert result["citation_category"] == "H_source_value_mismatch"


def test_prompt_clarifies_only_one_source_per_exact_marker():
    assert "Mỗi nhãn chỉ chứa một số nguồn" in SYSTEM_PROMPT
    assert "viết riêng [Nguồn 1] [Nguồn 2]" in SYSTEM_PROMPT


@pytest.mark.parametrize("answer,category", [
    ("Điểm đạt từ 5,0.", "A_no_marker"),
    ("Điểm đạt từ 5,0 [Nguồn 9].", "C_out_of_range"),
    ("Metadata: document_id=secret [Nguồn 1].", "non_citation_validation_failure"),
])
def test_diagnostic_categories_and_cleanliness_redaction(answer, category):
    result = citation_diagnostic(answer, evidence())
    assert result["citation_category"] == category
    if "Metadata" in answer:
        assert result["raw_final_answer"] is None
