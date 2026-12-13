import json
from pathlib import Path

import pytest

from app.services.advisor.evidence import from_structured_result
from app.services.advisor.messages import INSUFFICIENT_EVIDENCE_MESSAGE
from app.services.advisor.models import EvidenceType
from app.services.advisor.service import HealthAdvisorService
from app.services.document.manifest import load_dataset_manifest
from app.services.evaluation.answers import (
    AnswerEvaluationDatasetError,
    AnswerEvaluationQuestion,
    calculate_answer_metrics,
    evaluate_answer_case,
    load_answer_evaluation_dataset,
)
from app.services.routing.models import QueryRoute
from app.services.structured.factory import build_structured_query_service


def _question(**overrides: object) -> AnswerEvaluationQuestion:
    data: dict[str, object] = {
        "id": "q-1",
        "category": "dinh_duong_co_ban",
        "question": "100 g chuối tiêu cung cấp bao nhiêu kcal?",
        "expected_route": "RAG_HEALTH",
        "expected_facts": [
            {"fact": "89 kcal", "acceptable_phrases": ["89 kcal"]}
        ],
        "expected_source_document": "nutrition-basics",
        "expected_page": None,
        "expected_provenance": "derived_from_official_web",
        "answerable": True,
        "expected_refusal": False,
        "notes": "Known nutrition fact",
    }
    data.update(overrides)
    return AnswerEvaluationQuestion.model_validate(data)


def _evidence() -> list[dict[str, object]]:
    return [
        {
            "content": "100 g chuối tiêu cung cấp 89 kcal và 2,6 g chất xơ.",
            "document_id": "nutrition-basics",
            "title": "Dinh dưỡng cơ bản cho người trưởng thành",
            "page_number": None,
            "source_url": "https://viendinhduong.vn",
            "version": "2026",
            "provenance_type": "derived_from_official_web",
        }
    ]


def _source() -> list[dict[str, object]]:
    return [
        {
            "document_id": "nutrition-basics",
            "title": "Dinh dưỡng cơ bản cho người trưởng thành",
            "page_number": None,
            "source_url": "https://viendinhduong.vn",
            "version": "2026",
            "provenance_type": "derived_from_official_web",
            "publisher": "Viện Dinh dưỡng Quốc gia",
            "audience": "Người trưởng thành tại Việt Nam",
            "region": "Việt Nam",
        }
    ]


def test_project_answer_dataset_has_required_size_and_routes() -> None:
    dataset = load_answer_evaluation_dataset(
        Path("eval/answer_questions.json")
    )

    assert len(dataset.questions) == 33
    routes = {item.expected_route for item in dataset.questions}
    assert QueryRoute.RAG_HEALTH in routes
    assert QueryRoute.UNKNOWN in routes
    assert all(
        item.expected_route in {QueryRoute.RAG_HEALTH, QueryRoute.UNKNOWN}
        for item in dataset.questions
    )
    assert any(item.expected_provenance == "official_document" for item in dataset.questions)
    assert any(not item.answerable for item in dataset.questions)
    assert any(item.history for item in dataset.questions)


def test_evaluation_accepts_digit_when_evidence_spells_number_with_unit() -> None:
    question = _question(
        question="Người trưởng thành nên vận động bao nhiêu ngày mỗi tuần?",
        expected_facts=[
            {"fact": "5 ngày", "acceptable_phrases": ["5 ngày"]}
        ],
    )
    evidence = [
        {
            "content": "Có thể chia thành 30 phút mỗi ngày, năm ngày một tuần.",
            "document_id": "nutrition-basics",
            "provenance_type": "derived_from_official_web",
        }
    ]

    result = evaluate_answer_case(
        question,
        actual_route=QueryRoute.RAG_HEALTH,
        answer="Nên vận động 5 ngày mỗi tuần [Nguồn 1].",
        sources=[evidence[0]],
        evidence=evidence,
        latency_ms=1,
        llm_called=True,
    )

    assert result["hallucinated"] is False
    assert result["unsupported_concrete_values"] == []


def test_answer_case_checks_facts_citations_and_supported_values() -> None:
    result = evaluate_answer_case(
        _question(),
        actual_route=QueryRoute.RAG_HEALTH,
        answer="100 g chuối tiêu cung cấp 89 kcal [Nguồn 1].",
        sources=_source(),
        evidence=_evidence(),
        latency_ms=1200,
        llm_called=True,
    )

    assert result["fact_coverage"] == 1.0
    assert result["citation_valid"] is True
    assert result["hallucinated"] is False
    assert result["failure_causes"] == []


def test_nonexistent_citation_and_unsupported_number_are_detected() -> None:
    result = evaluate_answer_case(
        _question(),
        actual_route=QueryRoute.RAG_HEALTH,
        answer="100 g chuối tiêu cung cấp 120 kcal [Nguồn 2].",
        sources=_source(),
        evidence=_evidence(),
        latency_ms=900,
        llm_called=True,
    )

    assert result["citation_valid"] is False
    assert "120" in result["unsupported_concrete_values"]
    assert result["hallucinated"] is True


def test_chain_of_thought_style_trace_is_detected_as_thinking_leakage() -> None:
    result = evaluate_answer_case(
        _question(),
        actual_route=QueryRoute.RAG_HEALTH,
        answer="Okay, let's tackle this question. First, I need to inspect sources.",
        sources=_source(),
        evidence=_evidence(),
        latency_ms=100,
        llm_called=True,
    )

    assert result["thinking_leakage"] is True
    assert "llm_generation" in result["failure_causes"]


def test_expected_refusal_is_counted_without_sources() -> None:
    result = evaluate_answer_case(
        _question(
            expected_facts=[],
            expected_source_document=None,
            expected_page=None,
            expected_provenance=None,
            answerable=False,
            expected_refusal=True,
        ),
        actual_route=QueryRoute.RAG_HEALTH,
        answer=INSUFFICIENT_EVIDENCE_MESSAGE,
        sources=[],
        evidence=_evidence(),
        latency_ms=2,
        llm_called=False,
    )

    assert result["refusal_correct"] is True
    assert result["citation_valid"] is True
    assert result["hallucinated"] is False


def test_metrics_separate_structured_and_rag_latency() -> None:
    results = [
        {
            "expected_route": "STRUCTURED_NUTRITION",
            "category": "dinh_duong_thuc_pham",
            "answerable": True,
            "route_correct": True,
            "fact_coverage": 1.0,
            "citation_valid": True,
            "refused": False,
            "refusal_correct": True,
            "hallucinated": False,
            "thinking_leakage": False,
            "latency_ms": 2.0,
            "llm_called": False,
            "failure_causes": [],
        },
        {
            "expected_route": "RAG_HEALTH",
            "category": "dinh_duong_co_ban",
            "answerable": True,
            "route_correct": True,
            "fact_coverage": 0.5,
            "citation_valid": True,
            "refused": False,
            "refusal_correct": True,
            "hallucinated": False,
            "thinking_leakage": False,
            "latency_ms": 1000.0,
            "llm_called": True,
            "failure_causes": ["llm_generation"],
        },
    ]

    metrics = calculate_answer_metrics(results)

    assert metrics["structured_fact_accuracy"] == 1.0
    assert metrics["rag_required_fact_coverage"] == 0.5
    assert metrics["latency_ms"]["structured"]["average"] == 2.0
    assert metrics["latency_ms"]["rag_llm"]["average"] == 1000.0


def test_metrics_count_execution_errors_without_diluting_hallucination_rate() -> None:
    results = [
        {
            "expected_route": "RAG_HEALTH",
            "category": "an_toan_thuc_pham",
            "answerable": True,
            "route_correct": True,
            "fact_coverage": 0.0,
            "citation_valid": False,
            "refused": False,
            "refusal_correct": True,
            "hallucinated": False,
            "thinking_leakage": True,
            "latency_ms": 1000.0,
            "llm_called": True,
            "execution_error": "MalformedAdvisorResponseError",
            "failure_causes": ["llm_generation"],
        }
    ]

    metrics = calculate_answer_metrics(results)

    assert metrics["execution_error_count"] == 1
    assert metrics["thinking_leakage_count"] == 1
    assert metrics["hallucination_rate"] is None


def test_metrics_keep_unmeasured_translation_cases_but_exclude_them_from_scores() -> None:
    measured = {
        "expected_route": "RAG_HEALTH",
        "category": "dinh_duong_co_ban",
        "answerable": True,
        "route_correct": True,
        "fact_coverage": 1.0,
        "citation_valid": True,
        "refused": False,
        "refusal_correct": True,
        "hallucinated": False,
        "thinking_leakage": False,
        "latency_ms": 100.0,
        "llm_called": True,
        "failure_causes": [],
    }
    unmeasured = {
        **measured,
        "measurement_status": "CHƯA ĐO",
        "route_correct": False,
        "fact_coverage": 0.0,
        "refused": True,
        "refusal_correct": False,
    }

    metrics = calculate_answer_metrics([measured, unmeasured])

    assert metrics["total_questions"] == 2
    assert metrics["measured_questions"] == 1
    assert metrics["unmeasured_questions"] == 1
    assert metrics["measurement_coverage"] == 0.5
    assert metrics["routing_accuracy"] == 1.0
    assert metrics["rag_required_fact_coverage"] == 1.0


def test_metrics_allow_all_translation_cases_to_be_unmeasured() -> None:
    unmeasured = {
        "measurement_status": "CHƯA ĐO",
        "expected_route": "RAG_HEALTH",
        "category": "dinh_duong_co_ban",
        "answerable": True,
        "failure_causes": ["query_translation"],
    }

    metrics = calculate_answer_metrics([unmeasured])

    assert metrics["total_questions"] == 1
    assert metrics["measured_questions"] == 0
    assert metrics["unmeasured_questions"] == 1
    assert metrics["routing_accuracy"] is None


def test_invalid_dataset_raises_domain_error(tmp_path: Path) -> None:
    path = tmp_path / "invalid.json"
    path.write_text(json.dumps({"schema_version": 1}), encoding="utf-8")

    with pytest.raises(AnswerEvaluationDatasetError):
        load_answer_evaluation_dataset(path)


class _UnexpectedRetrieval:
    def search(self, query: str) -> tuple[object, ...]:
        raise AssertionError("Structured/UNKNOWN evaluation must not retrieve")


class _UnexpectedGenerator:
    def generate(self, *, question: str, evidence_context: str) -> str:
        raise AssertionError("Structured/UNKNOWN evaluation must not call the LLM")


@pytest.mark.skipif(
    not Path("artifacts/structured_data/manifests/health-nutrition-vn.json").is_file(),
    reason="Packaged structured-data corpus was intentionally removed; chatbot uses PDF RAG",
)
def test_project_structured_and_unknown_cases_pass_without_live_providers() -> None:
    dataset = load_answer_evaluation_dataset(
        Path("eval/answer_questions.json")
    )
    structured = build_structured_query_service(
        load_dataset_manifest(
            Path("artifacts/structured_data/manifests/health-nutrition-vn.json")
        )
    )
    advisor = HealthAdvisorService(
        structured_query_service=structured,
        retrieval_service=_UnexpectedRetrieval(),  # type: ignore[arg-type]
        answer_generator=_UnexpectedGenerator(),
    )

    for question in dataset.questions:
        if question.expected_route == QueryRoute.RAG_HEALTH:
            continue
        structured_result = structured.query(question.question)
        result = advisor.answer(question.question)
        evidence = []
        if structured_result.data:
            evidence_type = (
                EvidenceType.STRUCTURED_NUTRITION
                if result.route == QueryRoute.STRUCTURED_NUTRITION
                else EvidenceType.STRUCTURED_BMI
            )
            evidence = [
                item.model_dump(mode="json")
                for item in from_structured_result(
                    data=structured_result.data,
                    sources=structured_result.sources,
                    evidence_type=evidence_type,
                )
            ]
        judgment = evaluate_answer_case(
            question,
            actual_route=result.route,
            answer=result.answer,
            sources=[item.model_dump(mode="json") for item in result.sources],
            evidence=evidence,
            latency_ms=0,
            llm_called=False,
        )

        assert judgment["route_correct"], question.id
        assert judgment["fact_coverage"] == 1.0, question.id
        assert judgment["citation_valid"], (question.id, judgment)
        assert not judgment["hallucinated"], (question.id, judgment)
        assert judgment["refusal_correct"], question.id
