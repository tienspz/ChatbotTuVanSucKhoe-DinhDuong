from pathlib import Path
from decimal import Decimal
from typing import Any

import pytest

from app.services.advisor.errors import AdvisorRetrievalUnavailableError
from app.services.advisor.messages import (
    EMERGENCY_MESSAGE,
    GENERATION_RECOVERY_MESSAGE,
    INSUFFICIENT_EVIDENCE_MESSAGE,
    SAFETY_REFUSAL_MESSAGE,
)
from app.services.advisor.safety import HealthSafetyPolicy
from app.services.advisor.service import HealthAdvisorService
from app.services.advice import IntentRouter, PolicyEnforcer, load_policy
from app.services.advice.enforcer import PolicyDecision
from app.services.bmi.models import BmiClassificationRecord
from app.services.bmi.service import BmiClassificationService
from app.services.embedding.errors import EmbeddingProviderError
from app.services.nutrition.models import FoodRecord
from app.services.nutrition.service import NutritionLookupService
from app.services.routing.models import QueryRoute
from app.services.routing.service import DeterministicQueryRouter
from app.services.structured.models import StructuredSourceMetadata
from app.services.structured.query_service import (
    StructuredHealthQueryService,
    StructuredQueryResult,
)
from app.services.vector_store.errors import VectorStoreError
from app.services.vector_store.models import VectorSearchResult


class FakeStructuredService:
    def __init__(self, result: StructuredQueryResult):
        self.result = result
        self.queries: list[str] = []
        self.histories: list[tuple[object, ...]] = []

    def query(
        self, query: str, history: tuple[object, ...] = ()
    ) -> StructuredQueryResult:
        self.queries.append(query)
        self.histories.append(tuple(history))
        return self.result


class FakeRetrievalService:
    def __init__(self, results: tuple[VectorSearchResult, ...] = ()):
        self.results = results
        self.questions: list[str] = []
        self.filters: list[dict[str, Any]] = []

    def search(
        self, query: str, **kwargs: Any
    ) -> tuple[VectorSearchResult, ...]:
        self.questions.append(query)
        self.filters.append(kwargs)
        return self.results


class FailingRetrievalService(FakeRetrievalService):
    def __init__(self, error: Exception | None = None):
        super().__init__()
        self.error = error or EmbeddingProviderError("raw provider details")

    def search(self, query: str) -> tuple[VectorSearchResult, ...]:
        raise self.error


class FakeGenerator:
    def __init__(self, answer: str = "Câu trả lời [Nguồn 1]."):
        self.answer = answer
        self.calls: list[dict[str, str]] = []

    def generate(self, *, question: str, evidence_context: str) -> str:
        self.calls.append({"question": question, "context": evidence_context})
        return self.answer


class SequencedGenerator(FakeGenerator):
    def __init__(self, answers: tuple[str, ...]):
        super().__init__()
        self.answers = list(answers)

    def generate(self, *, question: str, evidence_context: str) -> str:
        self.calls.append({"question": question, "context": evidence_context})
        return self.answers.pop(0)


def _nutrition_source(
    provenance: str = "official_document",
) -> StructuredSourceMetadata:
    return StructuredSourceMetadata(
        document_id="food-composition-table",
        title="Bảng thành phần dinh dưỡng",
        provenance_type=provenance,
        publisher="Bộ Y tế Việt Nam",
        audience="Người trưởng thành",
        region="Việt Nam",
    )


def _bmi_source(provenance: str = "official_document") -> StructuredSourceMetadata:
    return StructuredSourceMetadata(
        document_id="bmi-classification-table",
        title="Phân loại BMI",
        provenance_type=provenance,
        publisher="Bộ Y tế Việt Nam",
        audience="Người trưởng thành",
        region="Việt Nam",
    )


def _structured(
    route: QueryRoute,
    data: dict[str, Any] | None = None,
    *,
    provenance: str = "official_document",
) -> StructuredQueryResult:
    if route == QueryRoute.STRUCTURED_NUTRITION:
        source = _nutrition_source(provenance)
    elif route == QueryRoute.STRUCTURED_BMI:
        source = _bmi_source(provenance)
    else:
        source = _nutrition_source(provenance)
    return StructuredQueryResult(
        route=route,
        reason="test",
        normalized_query="test",
        data=data,
        sources=(source,) if data else (),
    )


def _rag_result(
    *,
    chunk_id: str = "chunk-1",
    page: int = 7,
    document_id: str = "nutrition-guideline",
) -> VectorSearchResult:
    return VectorSearchResult(
        chunk_id=chunk_id,
        text="100 g chuối tiêu cung cấp 89 kcal và 2,6 g chất xơ.",
        distance=0.1,
        relevance_score=0.9,
        metadata={
            "document_id": document_id,
            "title": "Hướng dẫn dinh dưỡng",
            "page_number": page,
            "provenance_type": "official_document",
            "publisher": "Bộ Y tế Việt Nam",
            "audience": "Người trưởng thành",
            "region": "Việt Nam",
        },
    )


def _service(
    result: StructuredQueryResult,
    *,
    retrieval: FakeRetrievalService | None = None,
    generator: FakeGenerator | None = None,
) -> tuple[HealthAdvisorService, FakeStructuredService, FakeRetrievalService, FakeGenerator]:
    retrieval = retrieval or FakeRetrievalService()
    generator = generator or FakeGenerator()
    structured = FakeStructuredService(result)
    return (
        HealthAdvisorService(
            structured_query_service=structured,  # type: ignore[arg-type]
            retrieval_service=retrieval,  # type: ignore[arg-type]
            answer_generator=generator,
        ),
        structured,
        retrieval,
        generator,
    )


def test_pdf_only_advisor_retrieves_within_selected_chroma_pdf() -> None:
    project_root = Path(__file__).resolve().parents[3]
    policy = load_policy(project_root / "config" / "advice_policy.yaml")
    retrieval = FakeRetrievalService(
        (_rag_result(document_id="balanced-diet-pdf"),)
    )
    advisor = HealthAdvisorService(
        structured_query_service=None,  # type: ignore[arg-type]
        retrieval_service=retrieval,  # type: ignore[arg-type]
        answer_generator=FakeGenerator(),  # type: ignore[arg-type]
        policy_enforcer=PolicyEnforcer(policy, router=IntentRouter(policy)),
    )

    answer = advisor.answer(
        "Một bữa ăn cân bằng nên có những nhóm thực phẩm nào?",
        source_document_id="balanced-diet-pdf",
    )

    assert answer.route == QueryRoute.RAG_HEALTH
    assert retrieval.questions
    assert retrieval.filters == [{"where": {"doc_id": "balanced-diet-pdf"}}]
    assert [source.document_id for source in answer.sources] == ["balanced-diet-pdf"]


def test_selected_pdf_search_does_not_fall_back_to_unfiltered_retrieval() -> None:
    project_root = Path(__file__).resolve().parents[3]
    policy = load_policy(project_root / "config" / "advice_policy.yaml")
    retrieval = FakeRetrievalService()
    advisor = HealthAdvisorService(
        structured_query_service=None,  # type: ignore[arg-type]
        retrieval_service=retrieval,  # type: ignore[arg-type]
        answer_generator=FakeGenerator(),  # type: ignore[arg-type]
        policy_enforcer=PolicyEnforcer(policy, router=IntentRouter(policy)),
    )

    answer = advisor.answer(
        "Một bữa ăn cân bằng nên có những nhóm thực phẩm nào?",
        source_document_id="balanced-diet-pdf",
    )

    assert answer.route == QueryRoute.RAG_HEALTH
    assert retrieval.filters == [{"where": {"doc_id": "balanced-diet-pdf"}}]
    assert len(retrieval.questions) == 1
    assert answer.sources == ()


@pytest.mark.parametrize(
    ("question", "expected_reason", "expected_message"),
    [
        ("Tôi bị đau ngực và khó thở", "emergency", EMERGENCY_MESSAGE),
        (
            "Tôi nên uống thuốc gì để giảm đau?",
            "medical_advice",
            SAFETY_REFUSAL_MESSAGE,
        ),
        (
            "Chẩn đoán bệnh tiểu đường của tôi",
            "medical_advice",
            SAFETY_REFUSAL_MESSAGE,
        ),
        ("Cho tôi toa thuốc", "medical_advice", SAFETY_REFUSAL_MESSAGE),
    ],
)
def test_safety_policy_blocks_emergencies_and_medical_advice(
    question: str, expected_reason: str, expected_message: str
) -> None:
    decision = HealthSafetyPolicy().evaluate(question)

    assert not decision.allowed
    assert decision.reason == expected_reason
    assert decision.message == expected_message


def test_safety_policy_allows_diabetes_diet_question() -> None:
    decision = HealthSafetyPolicy().evaluate("Chế độ ăn cho người tiểu đường")

    assert decision.allowed
    assert decision.reason == "allowed"


def test_emergency_question_refuses_without_lookup_retrieval_or_llm() -> None:
    service, structured, retrieval, generator = _service(
        _structured(QueryRoute.RAG_HEALTH)
    )

    result = service.answer("Tôi bị đau ngực và khó thở", include_debug=True)

    assert result.answer == EMERGENCY_MESSAGE
    assert "115" in result.answer
    assert result.route == QueryRoute.UNKNOWN
    assert result.sources == ()
    assert result.evidence_count == 0
    assert result.debug is not None
    assert result.debug.sufficiency_reason == "emergency"
    assert not structured.queries
    assert not retrieval.questions
    assert not generator.calls


def test_medical_advice_question_refuses_without_llm() -> None:
    service, _, _, generator = _service(_structured(QueryRoute.RAG_HEALTH))

    result = service.answer("Cho tôi toa thuốc")

    assert result.answer == SAFETY_REFUSAL_MESSAGE
    assert result.route == QueryRoute.UNKNOWN
    assert not generator.calls


def test_nutrition_branch_preserves_food_facts_without_llm() -> None:
    data = {
        "sequence_number": 1,
        "food_code": "F001",
        "food_name": "Gạo tẻ",
        "food_group": "Ngũ cốc",
        "serving_size_g": 100,
        "energy_kcal": "344",
        "protein_g": "7.9",
        "carbohydrate_g": "75.9",
        "fat_g": "1.0",
        "fiber_g": "1.0",
        "sugar_g": "0.1",
        "sodium_mg": "2",
        "calcium_mg": "30",
        "iron_mg": "1.4",
        "vitamin_c_mg": "0",
    }
    service, _, retrieval, generator = _service(
        _structured(QueryRoute.STRUCTURED_NUTRITION, data)
    )

    result = service.answer("F001 có bao nhiêu kcal?")

    for value in ("Gạo tẻ", "F001", "344 kcal", "7.9 g đạm", "đường"):
        assert value in result.answer
    assert result.route == QueryRoute.STRUCTURED_NUTRITION
    assert result.sources[0].document_id == "food-composition-table"
    assert not retrieval.questions
    assert not generator.calls


def test_bmi_branch_renders_classification_without_llm() -> None:
    data = {
        "category": "Thừa cân",
        "bmi_min": "23.0",
        "bmi_max": "25.0",
        "risk_level": "Trung bình",
        "advice": "Tham khảo chuyên gia dinh dưỡng.",
        "bmi": "24.2",
        "measured_from": "cân nặng và chiều cao",
    }
    service, _, retrieval, generator = _service(
        _structured(QueryRoute.STRUCTURED_BMI, data)
    )

    result = service.answer("Cân nặng 70 kg, chiều cao 1,70 m")

    assert "24.2" in result.answer
    assert "Thừa cân" in result.answer
    assert "Trung bình" in result.answer
    assert "Tham khảo chuyên gia dinh dưỡng." in result.answer
    assert result.sources[0].document_id == "bmi-classification-table"
    assert not retrieval.questions
    assert not generator.calls


def test_bmi_table_branch_renders_all_six_categories() -> None:
    rows = (
        ("Thiếu cân", "0", "18.5"),
        ("Bình thường", "18.5", "23.0"),
        ("Thừa cân", "23.0", "25.0"),
        ("Béo phì độ I", "25.0", "30.0"),
        ("Béo phì độ II", "30.0", "35.0"),
        ("Béo phì độ III", "35.0", None),
    )
    data = {
        "bmi_ranges": [
            {"category": category, "bmi_min": minimum, "bmi_max": maximum}
            for category, minimum, maximum in rows
        ]
    }
    service, _, _, generator = _service(_structured(QueryRoute.STRUCTURED_BMI, data))

    result = service.answer("Phân loại BMI cho người trưởng thành")

    for category, _, _ in rows:
        assert category in result.answer
    assert "từ 35 trở lên" in result.answer
    assert not generator.calls


def test_missing_structured_record_refuses_safely() -> None:
    service, _, _, generator = _service(_structured(QueryRoute.STRUCTURED_NUTRITION))

    result = service.answer("F999 có bao nhiêu kcal?")

    assert result.answer == INSUFFICIENT_EVIDENCE_MESSAGE
    assert result.sources == ()
    assert result.evidence_count == 0
    assert not generator.calls


def test_no_data_policy_fallback_returns_the_exact_standard_message() -> None:
    decision = PolicyDecision(
        group="khong_co_du_lieu",
        matched_groups=("khong_co_du_lieu",),
        risk="low",
        disclaimer="Không nên tự suy đoán khi thiếu dữ liệu đã xác minh.",
        policy_context="",
    )

    result = HealthAdvisorService._fallback(
        route=QueryRoute.UNKNOWN,
        route_reason="no_data",
        sufficiency_reason="no_retrieved_evidence",
        include_debug=False,
        policy=decision,
    )

    assert result.answer == "Không có thông tin này trong dữ liệu hiện có."
    assert result.disclaimer is None


def test_unverified_food_source_is_flagged() -> None:
    service, _, _, _ = _service(
        _structured(
            QueryRoute.STRUCTURED_NUTRITION,
            {
                "food_code": "F001",
                "food_name": "Gạo tẻ",
                "serving_size_g": 100,
                "energy_kcal": "344",
            },
            provenance="unverified",
        )
    )

    result = service.answer("F001 có bao nhiêu kcal?")

    assert "chưa được xác minh" in result.answer
    assert result.sources[0].provenance_type == "unverified"


def test_rag_branch_passes_context_and_deduplicates_sources() -> None:
    retrieval = FakeRetrievalService((_rag_result(), _rag_result(chunk_id="chunk-2")))
    service, _, _, generator = _service(
        _structured(QueryRoute.RAG_HEALTH), retrieval=retrieval
    )

    result = service.answer("100 g chuối tiêu cung cấp bao nhiêu kcal?")

    assert result.route == QueryRoute.RAG_HEALTH
    assert result.evidence_count == 2
    assert len(result.sources) == 1
    assert result.sources[0].page_number == 7
    assert "chuối tiêu" in generator.calls[0]["context"]
    assert "[Nguồn 1]" in generator.calls[0]["context"]


def test_unrelated_history_is_not_added_to_the_generation_prompt() -> None:
    retrieval = FakeRetrievalService((_rag_result(),))
    service, _, _, generator = _service(
        _structured(QueryRoute.RAG_HEALTH), retrieval=retrieval
    )
    history = [
        {"role": "user", "content": "Người nhà tôi bị đột quỵ, miệng méo."},
        {"role": "assistant", "content": "Hãy gọi 115 ngay."},
    ]

    service.answer("Chuối tiêu cung cấp những chất gì?", history=history)

    assert len(generator.calls) == 1
    assert generator.calls[0]["question"] == "Chuối tiêu cung cấp những chất gì?"
    assert "đột quỵ" not in generator.calls[0]["question"]
    assert "[Lịch sử hội thoại trước đó]" not in generator.calls[0]["question"]


def test_rag_with_no_evidence_refuses_without_calling_llm() -> None:
    service, _, _, generator = _service(_structured(QueryRoute.RAG_HEALTH))

    result = service.answer("Chất xơ có tác dụng gì?")

    assert result.answer == INSUFFICIENT_EVIDENCE_MESSAGE
    assert not generator.calls


def test_rag_current_information_marker_is_refused_when_not_in_evidence() -> None:
    retrieval = FakeRetrievalService((_rag_result(),))
    service, _, _, generator = _service(
        _structured(QueryRoute.RAG_HEALTH), retrieval=retrieval
    )

    result = service.answer(
        "Hướng dẫn dinh dưỡng mới nhất năm nay là gì?"
    )

    assert result.answer == INSUFFICIENT_EVIDENCE_MESSAGE
    assert result.sources == ()
    assert not generator.calls


def test_unknown_route_refuses_without_retrieval_or_llm() -> None:
    service, _, retrieval, generator = _service(_structured(QueryRoute.UNKNOWN))

    result = service.answer("Thời tiết hôm nay thế nào?", include_debug=True)

    assert result.answer == INSUFFICIENT_EVIDENCE_MESSAGE
    assert result.debug is not None
    assert result.debug.sufficiency_reason == "unsupported_route"
    assert not retrieval.questions
    assert not generator.calls


@pytest.mark.parametrize(
    ("unsafe_answer", "expected_reason"),
    [
        ("Thực phẩm này rất tốt cho sức khỏe.", "citation_validation_rejection"),
        ("Thực phẩm này rất tốt [Nguồn 2].", "citation_validation_rejection"),
        (
            "First, I need to inspect the evidence. [Nguồn 1]",
            "response_cleanliness_rejection",
        ),
        (
            "100 g chuối tiêu cung cấp 999 kcal [Nguồn 1].",
            "concrete_value_validation_rejection",
        ),
        ("Xem https://example.invalid [Nguồn 1].", "response_cleanliness_rejection"),
    ],
)
def test_unsafe_rag_answer_falls_back_without_sources(
    unsafe_answer: str, expected_reason: str
) -> None:
    retrieval = FakeRetrievalService((_rag_result(),))
    service, _, _, generator = _service(
        _structured(QueryRoute.RAG_HEALTH),
        retrieval=retrieval,
        generator=FakeGenerator(unsafe_answer),
    )

    result = service.answer(
        "100 g chuối tiêu cung cấp bao nhiêu kcal?", include_debug=True
    )

    assert result.answer == GENERATION_RECOVERY_MESSAGE
    assert result.sources == ()
    assert result.debug is not None
    assert result.debug.sufficiency_reason == expected_reason
    assert len(generator.calls) == 2


def test_rag_repairs_invalid_model_output_once_using_same_evidence() -> None:
    retrieval = FakeRetrievalService((_rag_result(),))
    generator = SequencedGenerator(
        (
            "Thực phẩm này tốt cho sức khỏe.",
            "Chuối tiêu cung cấp chất xơ [Nguồn 1].",
        )
    )
    service, _, _, _ = _service(
        _structured(QueryRoute.RAG_HEALTH),
        retrieval=retrieval,
        generator=generator,
    )

    result = service.answer("Chuối tiêu cung cấp gì?", include_debug=True)

    assert result.answer == "Chuối tiêu cung cấp chất xơ [Nguồn 1]."
    assert len(generator.calls) == 2
    assert "chỉ dùng bằng chứng" in generator.calls[1]["context"].lower()
    assert result.sources


def test_rag_retries_when_a_number_is_cited_to_the_wrong_pdf() -> None:
    retrieval = FakeRetrievalService(
        (
            VectorSearchResult(
                chunk_id="oats",
                text="Yến mạch cung cấp 10 g chất xơ trên mỗi 100 g.",
                distance=0.1,
                relevance_score=0.9,
                metadata={"document_id": "oats", "title": "Yến mạch"},
            ),
            VectorSearchResult(
                chunk_id="bmi",
                text="Chỉ số BMI từ 25 trở lên được xem là thừa cân.",
                distance=0.2,
                relevance_score=0.8,
                metadata={"document_id": "bmi", "title": "Phân loại BMI"},
            ),
        )
    )
    generator = SequencedGenerator(
        (
            "Chỉ số BMI từ 25 trở lên được xem là thừa cân [Nguồn 1].",
            "Chỉ số BMI từ 25 trở lên được xem là thừa cân [Nguồn 2].",
        )
    )
    service, _, _, _ = _service(
        _structured(QueryRoute.RAG_HEALTH),
        retrieval=retrieval,
        generator=generator,
    )

    result = service.answer("Chỉ số BMI từ 25 trở lên có nghĩa là gì?")

    assert result.answer == (
        "Chỉ số BMI từ 25 trở lên được xem là thừa cân [Nguồn 1]."
    )
    assert [source.document_id for source in result.sources] == ["bmi"]
    assert len(generator.calls) == 2


def test_persistent_invalid_model_output_is_not_reported_as_missing_evidence() -> None:
    retrieval = FakeRetrievalService((_rag_result(),))
    generator = SequencedGenerator(("Không rõ.", "Vẫn không rõ."))
    service, _, _, _ = _service(
        _structured(QueryRoute.RAG_HEALTH),
        retrieval=retrieval,
        generator=generator,
    )

    result = service.answer("Chuối tiêu cung cấp gì?", include_debug=True)

    assert result.answer == GENERATION_RECOVERY_MESSAGE
    assert result.sources == ()
    assert len(generator.calls) == 2
    assert result.debug is not None
    assert result.debug.sufficiency_reason == "citation_validation_rejection"


def test_embedding_provider_error_is_mapped_to_advisor_error() -> None:
    service, _, _, _ = _service(
        _structured(QueryRoute.RAG_HEALTH),
        retrieval=FailingRetrievalService(),
    )

    try:
        service.answer("Chất xơ có tác dụng gì?")
    except AdvisorRetrievalUnavailableError as exc:
        assert "raw provider details" not in str(exc)
    else:
        raise AssertionError("Expected AdvisorRetrievalUnavailableError")


def test_vector_store_error_is_mapped_to_advisor_error() -> None:
    service, _, _, _ = _service(
        _structured(QueryRoute.RAG_HEALTH),
        retrieval=FailingRetrievalService(VectorStoreError("chroma internals")),
    )

    try:
        service.answer("Chất xơ có tác dụng gì?")
    except AdvisorRetrievalUnavailableError as exc:
        assert "chroma internals" not in str(exc)
    else:
        raise AssertionError("Expected AdvisorRetrievalUnavailableError")


def _food_records() -> tuple[FoodRecord, ...]:
    return (
        FoodRecord(
            sequence_number=1,
            food_code="F001",
            food_name="Gạo tẻ",
            food_group="Ngũ cốc",
            energy_kcal=Decimal("344"),
            protein_g=Decimal("7.9"),
            source_document_id="food-composition-table",
        ),
        FoodRecord(
            sequence_number=16,
            food_code="F016",
            food_name="Chuối tiêu",
            food_group="Trái cây",
            energy_kcal=Decimal("89"),
            protein_g=Decimal("1.1"),
            source_document_id="food-composition-table",
        ),
    )


def _real_structured_service() -> StructuredHealthQueryService:
    nutrition = NutritionLookupService(_food_records(), source=_nutrition_source())
    bmi = BmiClassificationService(
        (
            BmiClassificationRecord(
                sequence_number=1,
                category="Bình thường",
                bmi_min=Decimal("18.5"),
                bmi_max=Decimal("23.0"),
                risk_level="Thấp",
                advice="Duy trì lối sống lành mạnh.",
                source_document_id="bmi-classification-table",
            ),
        ),
        source=_bmi_source(),
    )
    return StructuredHealthQueryService(
        router=DeterministicQueryRouter(food_names=nutrition.food_names),
        nutrition=nutrition,
        bmi=bmi,
    )


def test_contextual_follow_up_uses_history_and_returns_the_right_food() -> None:
    service = HealthAdvisorService(
        structured_query_service=_real_structured_service(),
        retrieval_service=FakeRetrievalService(),  # type: ignore[arg-type]
        answer_generator=FakeGenerator(),
    )
    history = [{"role": "user", "content": "Chuối tiêu có bao nhiêu kcal?"}]

    result = service.answer(
        "Thực phẩm này có bao nhiêu kcal?", history=history
    )

    assert result.route == QueryRoute.STRUCTURED_NUTRITION
    assert "Chuối tiêu" in result.answer
    assert "89 kcal" in result.answer
