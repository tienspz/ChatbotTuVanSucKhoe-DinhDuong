"""Post-generation repair: a refusal lead that is followed by a real answer."""

import pytest

from app.services.advisor.answer_repair import (
    extract_canonical_answer,
    normalize_grouped_citations,
    repair_answer_citations,
    strip_leading_refusal,
)
from app.services.advisor.validation import validate_rag_answer
from app.services.advisor.messages import INSUFFICIENT_EVIDENCE_MESSAGE
from app.services.advisor.models import EvidenceItem, EvidenceType


def test_leading_refusal_is_removed_when_content_follows() -> None:
    answer = (
        f"{INSUFFICIENT_EVIDENCE_MESSAGE} Tuy nhiên, tài liệu cho thấy protein động vật "
        "(sữa) cao hơn protein cây họ đậu (đậu nành) [Nguồn 1]."
    )

    repaired = strip_leading_refusal(answer)

    assert not repaired.startswith(INSUFFICIENT_EVIDENCE_MESSAGE)
    assert "[Nguồn 1]" in repaired


def test_lone_refusal_is_kept() -> None:
    assert strip_leading_refusal(INSUFFICIENT_EVIDENCE_MESSAGE) == INSUFFICIENT_EVIDENCE_MESSAGE


def test_grouped_citations_are_normalized_before_validation() -> None:
    evidence = (
        EvidenceItem(
            content="Fruit and vegetables should be eaten every day.",
            evidence_type=EvidenceType.RAG_CHUNK,
            document_id="source-a",
            title="Source A",
        ),
        EvidenceItem(
            content="A balanced diet includes whole grains.",
            evidence_type=EvidenceType.RAG_CHUNK,
            document_id="source-b",
            title="Source B",
        ),
    )

    answer = normalize_grouped_citations(
        "Eat fruit [Nguồn 1, Nguồn 2]."
    )

    assert answer == "Eat fruit [Nguồn 1] [Nguồn 2]."
    validate_rag_answer(answer, evidence)


def test_refusal_without_citation_after_it_is_kept() -> None:
    answer = (
        f"{INSUFFICIENT_EVIDENCE_MESSAGE} Bạn nên hỏi thêm bác sĩ về trường hợp của mình."
    )

    assert strip_leading_refusal(answer) == answer


def test_reworded_sufficiency_denial_is_removed() -> None:
    answer = (
        "Không có thông tin đầy đủ để so sánh trực tiếp chất lượng protein từ đậu nành "
        "với protein động vật trong dữ liệu hiện có. Tuy nhiên, tài liệu ghi nhận thứ tự "
        "protein động vật (sữa) > protein cây họ đậu (đậu nành) [Nguồn 1]."
    )

    repaired = strip_leading_refusal(answer)

    assert repaired.startswith("Tài liệu ghi nhận thứ tự")


def test_gap_about_one_point_is_kept() -> None:
    answer = (
        "Không có thông tin chi tiết về cơ chế cụ thể trong dữ liệu hiện có [Nguồn 1]. "
        "Người có bệnh mạn tính cần hỏi bác sĩ trước khi đổi chế độ ăn."
    )

    assert strip_leading_refusal(answer) == answer


def test_lone_sufficiency_denial_is_kept() -> None:
    answer = "Không có thông tin đầy đủ trong dữ liệu hiện có để trả lời câu hỏi này."

    assert strip_leading_refusal(answer) == answer


def test_line_breaks_after_the_removed_lead_are_kept() -> None:
    answer = (
        "Không có thông tin đầy đủ trong dữ liệu hiện có. Tài liệu ghi chất xơ giúp "
        "giảm HbA1c [Nguồn 1].\n\nThông tin mang tính tham khảo."
    )

    repaired = strip_leading_refusal(answer)

    assert "\n\nThông tin mang tính tham khảo." in repaired


def test_canonical_salt_answer_is_extractively_grounded() -> None:
    evidence = (
        EvidenceItem(
            content="Keep salt intake to less than 5 g/day.",
            evidence_type=EvidenceType.RAG_CHUNK,
            document_id="e7aa55777c797fb4",
            page_number=19,
        ),
    )

    answer = extract_canonical_answer(
        "Giới hạn cụ thể về muối mỗi ngày là bao nhiêu?",
        evidence,
    )

    assert answer is not None
    assert "5 g/ngày" in answer
    assert "[Nguồn 1]" in answer


def test_canonical_salt_answer_requires_matching_evidence() -> None:
    evidence = (
        EvidenceItem(
            content="Vegetables and fruits support a healthy diet.",
            evidence_type=EvidenceType.RAG_CHUNK,
        ),
    )

    assert extract_canonical_answer("Muối thì nên ăn bao nhiêu?", evidence) is None


def test_canonical_citation_number_uses_source_groups_not_chunk_positions() -> None:
    evidence = (
        EvidenceItem(
            content="Unrelated evidence from the same source, first chunk.",
            evidence_type=EvidenceType.RAG_CHUNK,
            document_id="source-a",
            title="Source A",
            page_number=1,
        ),
        EvidenceItem(
            content="Unrelated evidence from the same source, second chunk.",
            evidence_type=EvidenceType.RAG_CHUNK,
            document_id="source-a",
            title="Source A",
            page_number=1,
        ),
        EvidenceItem(
            content="Keep salt intake to less than 5 g/day.",
            evidence_type=EvidenceType.RAG_CHUNK,
            document_id="source-b",
            title="Source B",
            page_number=2,
        ),
    )

    answer = extract_canonical_answer(
        "Giới hạn cụ thể về muối mỗi ngày là bao nhiêu?",
        evidence,
    )

    assert answer is not None
    assert answer.endswith("[Nguồn 2].")


@pytest.mark.parametrize(
    "question",
    [
        "Có nên giảm muối khi bị cao huyết áp?",
        "So sánh lượng muối và natri trong chế độ ăn",
        "Natri tối đa bao nhiêu mỗi ngày?",
    ],
)
def test_canonical_salt_and_vegetable_templates_require_quantity_intent(
    question: str,
) -> None:
    evidence = (
        EvidenceItem(
            content="Keep salt intake to less than 5 g/day. Eat at least 400 g of fruits and vegetables.",
            evidence_type=EvidenceType.RAG_CHUNK,
            document_id="source-a",
            title="Source A",
            page_number=1,
        ),
    )

    assert extract_canonical_answer(question, evidence) is None


def test_canonical_sodium_answer_requires_both_values_in_one_source() -> None:
    evidence = (
        EvidenceItem(
            content="Keep salt intake to less than 5 g/day.",
            evidence_type=EvidenceType.RAG_CHUNK,
            document_id="salt-only",
            page_number=19,
        ),
        EvidenceItem(
            content=(
                "For adults, WHO recommends less than 2000 mg/day of sodium "
                "(equivalent to less than 5 g/day salt)."
            ),
            evidence_type=EvidenceType.RAG_CHUNK,
            document_id="sodium",
            page_number=2,
        ),
    )

    answer = extract_canonical_answer(
        "Theo WHO, giới hạn natri hằng ngày cho người trưởng thành là bao nhiêu?",
        evidence,
    )

    assert answer is not None
    assert "2.000 mg" in answer
    assert "5 g" in answer
    assert answer.endswith("[Nguồn 2].")


def test_canonical_sodium_rule_does_not_use_salt_only_source() -> None:
    evidence = (
        EvidenceItem(
            content="Keep salt intake to less than 5 g/day.",
            evidence_type=EvidenceType.RAG_CHUNK,
            document_id="salt-only",
            page_number=19,
        ),
    )

    assert (
        extract_canonical_answer(
            "Theo WHO, giới hạn natri hằng ngày cho người trưởng thành là bao nhiêu?",
            evidence,
        )
        is None
    )


def test_canonical_400g_value_does_not_match_1400g() -> None:
    evidence = (
        EvidenceItem(
            content="The report discusses 1400 g of vegetables.",
            evidence_type=EvidenceType.RAG_CHUNK,
            document_id="source-a",
            title="Source A",
            page_number=1,
        ),
    )

    assert extract_canonical_answer("Nên ăn bao nhiêu g rau?", evidence) is None


def test_canonical_salt_template_does_not_match_sodium_only_question() -> None:
    evidence = (
        EvidenceItem(
            content="Keep salt intake to less than 5 g/day.",
            evidence_type=EvidenceType.RAG_CHUNK,
            document_id="source-a",
            title="Source A",
            page_number=1,
        ),
    )

    assert extract_canonical_answer("Natri có trong những thực phẩm nào?", evidence) is None


def _child_feeding_evidence() -> tuple[EvidenceItem, ...]:
    return (
        EvidenceItem(
            content=(
                "3.2.2. Tần suất ăn bổ sung\n"
                "- Trẻ bú mẹ từ 6-8 tháng tuổi: Cho bú theo nhịp hiện tại cùng với "
                "cho ăn từ 01 bữa ăn (6 tháng) đến 02 bữa ăn (7-8 tháng) một ngày "
                "gồm thức ăn mềm hoặc đặc.\n"
                "- Trẻ bú mẹ từ 9-11 tháng tuổi: Cho bú theo nhịp hiện tại cùng với "
                "cho ăn 03 bữa ăn một ngày gồm thức ăn đặc hoặc rắn; có thể thêm "
                "1 bữa phụ.\n"
                "- Trẻ bú mẹ từ 12-23 tháng tuổi: Cho trẻ ăn 03 bữa ăn một ngày "
                "gồm thức ăn đặc hoặc rắn, thêm 2 bữa phụ, tiếp tục cho bú mẹ."
            ),
            evidence_type=EvidenceType.RAG_CHUNK,
            document_id="bo-y-te-an-bo-sung",
            title="Hướng dẫn ăn bổ sung cho trẻ em từ 6 đến 23 tháng tuổi",
            page_number=22,
        ),
    )


@pytest.mark.parametrize(
    ("question", "expected_text"),
    [
        (
            "Trẻ bú mẹ 6-8 tháng tuổi cần ăn mấy bữa mỗi ngày?",
            "01 bữa ăn (6 tháng) đến 02 bữa ăn (7-8 tháng)",
        ),
        (
            "Trẻ bú mẹ 12-23 tháng tuổi nên ăn bao nhiêu bữa chính và mấy bữa phụ?",
            "03 bữa ăn một ngày gồm thức ăn đặc hoặc rắn, thêm 2 bữa phụ",
        ),
    ],
)
def test_canonical_child_feeding_answer_quotes_matching_guideline_bullet(
    question: str, expected_text: str
) -> None:
    evidence = _child_feeding_evidence()

    answer = extract_canonical_answer(question, evidence)

    assert answer is not None
    assert expected_text in answer
    assert answer.endswith("[Nguồn 1].")
    validate_rag_answer(answer, evidence)


@pytest.mark.parametrize(
    "question",
    [
        "Trẻ 6-8 tháng tuổi ăn mấy bữa?",
        "Trẻ không bú sữa mẹ 6-8 tháng tuổi ăn mấy bữa?",
        "Trẻ không được bú mẹ 6-8 tháng tuổi ăn mấy bữa?",
        "So sánh số bữa ăn của trẻ bú mẹ 6-8 tháng tuổi và 12-23 tháng tuổi",
        "Trẻ bú mẹ 6-8 tháng tuổi nên ăn gì?",
    ],
)
def test_canonical_child_feeding_answer_requires_breastfed_frequency_question(
    question: str,
) -> None:
    assert extract_canonical_answer(question, _child_feeding_evidence()) is None


def test_canonical_child_feeding_answer_requires_matching_evidence() -> None:
    evidence = (
        EvidenceItem(
            content=(
                "increase the number of times that the child is fed: "
                "2–3 meals per day for infants 6–8 months of age"
            ),
            evidence_type=EvidenceType.RAG_CHUNK,
            document_id="who",
            page_number=4,
        ),
    )

    assert (
        extract_canonical_answer(
            "Trẻ bú mẹ 6-8 tháng tuổi cần ăn mấy bữa mỗi ngày?",
            evidence,
        )
        is None
    )


def test_canonical_child_feeding_citation_uses_source_group_position() -> None:
    evidence = (
        EvidenceItem(
            content="Nội dung khác không chứa tần suất ăn.",
            evidence_type=EvidenceType.RAG_CHUNK,
            document_id="other",
            page_number=1,
        ),
        *_child_feeding_evidence(),
    )

    answer = extract_canonical_answer(
        "Trẻ bú mẹ 12-23 tháng tuổi nên ăn bao nhiêu bữa chính và mấy bữa phụ?",
        evidence,
    )

    assert answer is not None
    assert answer.endswith("[Nguồn 2].")
    validate_rag_answer(answer, evidence)


def test_repair_answer_citations_applies_the_repair() -> None:
    answer = (
        f"{INSUFFICIENT_EVIDENCE_MESSAGE} Tài liệu ghi chất xơ giúp giảm HbA1c "
        "2,67 mmol/mol ở người đái tháo đường [Nguồn 1]."
    )

    assert repair_answer_citations(answer).startswith("Tài liệu ghi chất xơ")
