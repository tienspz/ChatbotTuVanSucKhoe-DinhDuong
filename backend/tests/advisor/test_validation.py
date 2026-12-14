import pytest

from app.services.advisor.errors import (
    CitationValidationError,
    MalformedAdvisorResponseError,
)
from app.services.advisor.models import EvidenceItem, EvidenceType
from app.services.advisor.validation import (
    unsupported_concrete_values,
    validate_rag_answer,
)


def _evidence() -> tuple[EvidenceItem, ...]:
    return (
        EvidenceItem(
            content="100 g chuối tiêu cung cấp 89 kcal và 2,6 g chất xơ.",
            evidence_type=EvidenceType.RAG_CHUNK,
            document_id="nutrition-1",
            title="Hướng dẫn dinh dưỡng",
            page_number=7,
        ),
    )


def test_valid_rag_answer_uses_existing_marker_and_supported_values() -> None:
    validate_rag_answer(
        "100 g chuối tiêu cung cấp 89 kcal và 2,6 g chất xơ [Nguồn 1].",
        _evidence(),
    )


@pytest.mark.parametrize(
    "answer",
    [
        "100 g chuối tiêu cung cấp 89 kcal.",
        "100 g chuối tiêu cung cấp 89 kcal [Nguồn 2].",
        "Okay, let's inspect Metadata: document_id=x [Nguồn 1].",
        "Bạn là trợ lý tư vấn dinh dưỡng [Nguồn 1].",
        "100 g chuối tiêu cung cấp 999 kcal [Nguồn 1].",
        "Xem https://example.invalid [Nguồn 1].",
    ],
)
def test_invalid_rag_answers_are_rejected(answer: str) -> None:
    with pytest.raises(MalformedAdvisorResponseError):
        validate_rag_answer(answer, _evidence())


def test_source_number_is_ignored_by_concrete_value_guard() -> None:
    assert unsupported_concrete_values("Đủ bằng chứng [Nguồn 1].", _evidence()) == ()


def test_fraction_is_supported_when_both_components_are_in_evidence() -> None:
    evidence = (
        EvidenceItem(
            content="Mỗi 100 g cung cấp 4 g chất xơ và 4 g đạm.",
            evidence_type=EvidenceType.RAG_CHUNK,
            document_id="nutrition-2",
        ),
    )

    assert unsupported_concrete_values("Tỷ lệ là 4/4 [Nguồn 1].", evidence) == ()


def test_rag_answer_rejects_value_supported_only_by_an_uncited_source() -> None:
    evidence = (
        EvidenceItem(
            content="100 g yến mạch cung cấp 10 g chất xơ.",
            evidence_type=EvidenceType.RAG_CHUNK,
            document_id="oats",
            title="Yến mạch",
        ),
        EvidenceItem(
            content="Chỉ số BMI từ 25 trở lên được xem là thừa cân.",
            evidence_type=EvidenceType.RAG_CHUNK,
            document_id="bmi",
            title="Phân loại BMI",
        ),
    )

    with pytest.raises(MalformedAdvisorResponseError):
        validate_rag_answer("BMI 25 trở lên được xem là thừa cân [Nguồn 1].", evidence)


def test_rag_answer_requires_numeric_claims_to_cite_the_supporting_source() -> None:
    evidence = (
        EvidenceItem(
            content="100 g yến mạch cung cấp 10 g chất xơ.",
            evidence_type=EvidenceType.RAG_CHUNK,
            document_id="oats",
            title="Yến mạch",
        ),
        EvidenceItem(
            content="Chỉ số BMI từ 25 trở lên được xem là thừa cân.",
            evidence_type=EvidenceType.RAG_CHUNK,
            document_id="bmi",
            title="Phân loại BMI",
        ),
    )

    with pytest.raises(MalformedAdvisorResponseError):
        validate_rag_answer(
            "100 g yến mạch có 10 g chất xơ [Nguồn 1]. "
            "BMI từ 25 trở lên được xem là thừa cân [Nguồn 1].",
            evidence,
        )


def test_rag_answer_accepts_numeric_claim_citing_its_supporting_source() -> None:
    evidence = (
        EvidenceItem(
            content="100 g yến mạch cung cấp 10 g chất xơ.",
            evidence_type=EvidenceType.RAG_CHUNK,
            document_id="oats",
            title="Yến mạch",
        ),
        EvidenceItem(
            content="Chỉ số BMI từ 25 trở lên được xem là thừa cân.",
            evidence_type=EvidenceType.RAG_CHUNK,
            document_id="bmi",
            title="Phân loại BMI",
        ),
    )

    validate_rag_answer(
        "100 g yến mạch có 10 g chất xơ [Nguồn 1]. "
        "BMI từ 25 trở lên được xem là thừa cân [Nguồn 2].",
        evidence,
    )


def test_unit_conversion_between_mcg_and_mg_is_rejected() -> None:
    evidence = (
        EvidenceItem(
            content="Người trưởng thành cần 400 mcg folate mỗi ngày.",
            evidence_type=EvidenceType.RAG_CHUNK,
            document_id="nutrition-1",
            title="Hướng dẫn dinh dưỡng",
            page_number=3,
        ),
    )

    with pytest.raises(Exception) as excinfo:
        validate_rag_answer("Người trưởng thành cần 400 mg folate mỗi ngày [Nguồn 1].", evidence)

    assert "đơn vị" in str(excinfo.value)


def test_matching_value_and_unit_pair_is_accepted() -> None:
    evidence = (
        EvidenceItem(
            content="Người trưởng thành cần 400 mcg folate mỗi ngày.",
            evidence_type=EvidenceType.RAG_CHUNK,
            document_id="nutrition-1",
            title="Hướng dẫn dinh dưỡng",
            page_number=3,
        ),
    )

    validate_rag_answer("Người trưởng thành cần 400 mcg folate mỗi ngày [Nguồn 1].", evidence)


def _two_sources() -> tuple[EvidenceItem, ...]:
    return (
        EvidenceItem(
            content="Eat at least 400 g of fruits and vegetables a day.",
            evidence_type=EvidenceType.RAG_CHUNK,
            document_id="who-1",
            title="WHO fact sheet",
            page_number=19,
        ),
        EvidenceItem(
            content="BMI from 25 is classified as overweight.",
            evidence_type=EvidenceType.RAG_CHUNK,
            document_id="bmi-1",
            title="BMI classification",
            page_number=1,
        ),
    )


def test_source_label_after_the_period_cites_the_previous_sentence() -> None:
    validate_rag_answer(
        "Nên ăn ít nhất 400 g rau và trái cây mỗi ngày. [Nguồn 1] "
        "BMI từ 25 trở lên được xem là thừa cân [Nguồn 2].",
        _two_sources(),
    )


def test_source_label_after_the_period_does_not_cover_a_wrong_source() -> None:
    with pytest.raises(MalformedAdvisorResponseError):
        validate_rag_answer(
            "Nên ăn ít nhất 400 g rau và trái cây mỗi ngày. [Nguồn 2] "
            "BMI từ 25 trở lên được xem là thừa cân [Nguồn 2].",
            _two_sources(),
        )


def test_year_not_in_evidence_is_rejected() -> None:
    with pytest.raises(MalformedAdvisorResponseError) as excinfo:
        validate_rag_answer(
            "Nên ăn ít nhất 400 g rau và trái cây mỗi ngày [Nguồn 1]. "
            "Hướng dẫn năm 2026 cũng nói vậy [Nguồn 1].",
            _two_sources(),
        )

    assert "năm" in str(excinfo.value)


def test_year_present_in_evidence_is_accepted() -> None:
    evidence = (
        EvidenceItem(
            content=(
                "Dietary Guidelines for Americans, 2025-2030. Eat at least "
                "400 g of fruits and vegetables a day."
            ),
            evidence_type=EvidenceType.RAG_CHUNK,
            document_id="dga-1",
            title="Dietary Guidelines",
            page_number=5,
        ),
    )

    validate_rag_answer(
        "Hướng dẫn 2025–2030 khuyến nghị ăn ít nhất 400 g rau và trái cây "
        "mỗi ngày [Nguồn 1].",
        evidence,
    )


def test_quantity_with_unit_is_not_read_as_a_year() -> None:
    evidence = (
        EvidenceItem(
            content="For adults, WHO recommends less than 2000 mg/day of sodium.",
            evidence_type=EvidenceType.RAG_CHUNK,
            document_id="who-1",
            title="WHO fact sheet",
            page_number=2,
        ),
    )

    validate_rag_answer(
        "Người trưởng thành nên dùng dưới 2000 mg natri mỗi ngày [Nguồn 1].",
        evidence,
    )


def _single_source(content: str) -> tuple[EvidenceItem, ...]:
    return (
        EvidenceItem(
            content=content,
            evidence_type=EvidenceType.RAG_CHUNK,
            document_id="who-1",
            title="WHO fact sheet",
            page_number=2,
        ),
    )


def test_thousands_separator_matches_plain_number() -> None:
    validate_rag_answer(
        "Người trưởng thành nên dùng dưới 2.000 mg natri mỗi ngày [Nguồn 1].",
        _single_source("For adults, WHO recommends less than 2000 mg/day of sodium."),
    )


def test_thousands_reading_does_not_accept_a_different_number() -> None:
    with pytest.raises(MalformedAdvisorResponseError):
        validate_rag_answer(
            "Người trưởng thành nên dùng dưới 2.000 mg natri mỗi ngày [Nguồn 1].",
            _single_source("For adults, WHO recommends less than 2300 mg/day of sodium."),
        )


def test_percent_sign_matches_percent_word() -> None:
    validate_rag_answer(
        "Hãy hạn chế đường tự do dưới 10% tổng năng lượng [Nguồn 1].",
        _single_source(
            "Limit intake of free sugars to less than 10 percent of total energy intake."
        ),
    )


def test_glued_unit_in_evidence_supports_spaced_answer_value() -> None:
    validate_rag_answer(
        "Nên ăn ít nhất 400 g rau và trái cây mỗi ngày [Nguồn 1].",
        _single_source("Eat at least 400g of fruits and vegetables a day."),
    )


def test_numeric_sentence_without_its_own_label_is_rejected() -> None:
    with pytest.raises(MalformedAdvisorResponseError) as excinfo:
        validate_rag_answer(
            "Nên ăn ít nhất 400 g rau và trái cây mỗi ngày. "
            "BMI từ 25 trở lên được xem là thừa cân [Nguồn 2].",
            _two_sources(),
        )

    assert "nhãn nguồn riêng" in str(excinfo.value)


def _salt_sources() -> tuple[EvidenceItem, ...]:
    return (
        EvidenceItem(
            content="Keep salt intake to less than 5 g/day.",
            evidence_type=EvidenceType.RAG_CHUNK,
            document_id="who-1",
            title="WHO fact sheet",
            page_number=1,
        ),
        EvidenceItem(
            content="WHO recommends less than 2000 mg/day of sodium for adults.",
            evidence_type=EvidenceType.RAG_CHUNK,
            document_id="who-2",
            title="WHO sodium guideline",
            page_number=2,
        ),
    )


def test_mismatched_value_message_names_the_source_that_holds_it() -> None:
    with pytest.raises(CitationValidationError) as excinfo:
        validate_rag_answer(
            "Giữ lượng muối dưới 5 g/ngày [Nguồn 1], "
            "tương đương khoảng 2.000 mg natri [Nguồn 1].",
            _salt_sources(),
        )

    message = str(excinfo.value)
    assert "2000" in message
    assert "[Nguồn 2]" in message


def test_value_cited_to_the_source_that_holds_it_is_accepted() -> None:
    validate_rag_answer(
        "Giữ lượng muối dưới 5 g/ngày [Nguồn 1], "
        "tương đương khoảng 2.000 mg natri [Nguồn 2].",
        _salt_sources(),
    )


def _two_salt_sources() -> tuple[EvidenceItem, ...]:
    return (
        EvidenceItem(
            content="Keep salt intake to less than 5 g/day.",
            evidence_type=EvidenceType.RAG_CHUNK,
            document_id="who-1",
            title="WHO fact sheet",
            page_number=1,
        ),
        EvidenceItem(
            content="Adults should keep salt below 5 g/day.",
            evidence_type=EvidenceType.RAG_CHUNK,
            document_id="who-2",
            title="WHO salt guideline",
            page_number=3,
        ),
    )


def test_canonical_sodium_answer_passes_value_and_citation_validation() -> None:
    from app.services.advisor.answer_repair import extract_canonical_answer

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
    validate_rag_answer(answer, evidence)


def test_grouped_label_is_rejected_with_a_rewrite_instruction() -> None:
    with pytest.raises(CitationValidationError) as excinfo:
        validate_rag_answer(
            "Giữ muối dưới 5 g/ngày [Nguồn 1, Nguồn 2].", _two_salt_sources()
        )

    message = str(excinfo.value)
    assert "[Nguồn 1, Nguồn 2]" in message
    assert "Mỗi nhãn chỉ chứa một số nguồn" in message
    assert "[Nguồn 1] [Nguồn 2]" in message


def test_separate_labels_are_accepted_for_the_same_sentence() -> None:
    validate_rag_answer(
        "Giữ muối dưới 5 g/ngày [Nguồn 1] [Nguồn 2].", _two_salt_sources()
    )


def test_salt_per_day_is_not_read_as_ten_days() -> None:
    from app.services.advisor.concrete_values import extract_concrete_values

    assert extract_concrete_values("dưới 5 g muối/ngày") == {"5"}
    assert extract_concrete_values("mười ngày") == {"10"}


def test_leading_zero_decimal_is_not_read_as_thousands() -> None:
    from app.services.advisor.concrete_values import normalize_concrete_value

    assert normalize_concrete_value("0.830") == "0.83"
    assert normalize_concrete_value("0,830") == "0.83"
    assert normalize_concrete_value("0.125") == "0.125"
    assert normalize_concrete_value("2.000") == "2000"
