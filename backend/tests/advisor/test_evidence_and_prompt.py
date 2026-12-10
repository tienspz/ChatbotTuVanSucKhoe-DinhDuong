from app.services.advisor.evidence import (
    align_answer_citations,
    citations_from_evidence,
    format_evidence_context,
    from_structured_result,
    from_vector_results,
)
from app.services.advisor.models import EvidenceItem, EvidenceType
from app.services.advisor.prompts import HEALTH_ADVISOR_PROMPT, SYSTEM_PROMPT
from app.services.structured.models import StructuredSourceMetadata
from app.services.vector_store.models import VectorSearchResult


def test_prompt_injects_context_and_requires_vietnamese_output() -> None:
    messages = HEALTH_ADVISOR_PROMPT.format_messages(
        question="100 g chuối tiêu cung cấp bao nhiêu kcal?",
        evidence_context="[Nguồn 1] 100 g chuối tiêu cung cấp 89 kcal.",
    )

    assert "Trả lời bằng tiếng Việt" in SYSTEM_PROMPT
    assert "Không tự tạo" in SYSTEM_PROMPT
    assert "[Nguồn 1] 100 g chuối tiêu cung cấp 89 kcal." in messages[1].content
    assert "100 g chuối tiêu cung cấp bao nhiêu kcal?" in messages[1].content


def test_vector_evidence_preserves_null_and_unverified_metadata() -> None:
    result = VectorSearchResult(
        chunk_id="chunk-1",
        text="Hướng dẫn thử nghiệm",
        distance=0.2,
        relevance_score=0.8,
        metadata={
            "document_id": "doc-1",
            "title": "Hướng dẫn dinh dưỡng",
            "provenance_type": "unverified",
        },
    )

    evidence = from_vector_results((result,))[0]

    assert evidence.page_number is None
    assert evidence.source_url is None
    assert evidence.provenance_type == "unverified"
    assert "trang=không có" in format_evidence_context((evidence,))


def test_citations_are_deduplicated_without_fabricating_metadata() -> None:
    item = EvidenceItem(
        content="Nội dung",
        evidence_type=EvidenceType.RAG_CHUNK,
        document_id="doc-1",
        title="Hướng dẫn dinh dưỡng",
        page_number=7,
        provenance_type="official_document",
    )

    citations = citations_from_evidence((item, item))

    assert len(citations) == 1
    assert citations[0].page_number == 7
    assert citations[0].source_url is None
    assert format_evidence_context((item, item)).count("[Nguồn 1]") == 2
    assert "[Nguồn 2]" not in format_evidence_context((item, item))


def test_answer_citations_keep_only_used_sources_and_renumber_them() -> None:
    evidence = tuple(
        EvidenceItem(
            content=f"Bằng chứng {index}",
            evidence_type=EvidenceType.RAG_CHUNK,
            document_id=f"doc-{index}",
            title=f"Tài liệu {index}",
        )
        for index in range(1, 4)
    )

    answer, sources = align_answer_citations(
        "Ý thứ nhất [Nguồn 2]. Ý thứ hai [Nguồn 3] [Nguồn 2].", evidence
    )

    assert answer == "Ý thứ nhất [Nguồn 1]. Ý thứ hai [Nguồn 2] [Nguồn 1]."
    assert [source.document_id for source in sources] == ["doc-2", "doc-3"]


def test_structured_citation_preserves_effective_date() -> None:
    source = StructuredSourceMetadata(
        document_id="bmi-classification-table",
        title="Phân loại BMI",
        effective_date="2024-06-01",
        provenance_type="official_document",
    )
    evidence = from_structured_result(
        data={"bmi": 22.5, "classification": "Bình thường"},
        sources=(source,),
        evidence_type=EvidenceType.STRUCTURED_BMI,
    )

    citation = citations_from_evidence(evidence)[0]

    assert source.effective_date == "2024-06-01"
    assert evidence[0].effective_date == "2024-06-01"
    assert citation.effective_date == "2024-06-01"
    assert "ngày hiệu lực=2024-06-01" in format_evidence_context(evidence)
