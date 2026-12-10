from app.services.advisor.models import EvidenceItem, EvidenceType
from scripts.eval.evaluate_generation_models import (
    classify_failure,
    select_candidate,
    summarize_cases,
)


def _evidence() -> tuple[EvidenceItem, ...]:
    return (
        EvidenceItem(
            content="Trong 100 g chuối tiêu có khoảng 89 kcal và 2,6 g chất xơ.",
            evidence_type=EvidenceType.RAG_CHUNK,
            document_id="nutrition-basics",
            title="Dinh dưỡng cơ bản cho người trưởng thành",
            page_number=None,
        ),
    )


def test_failure_classifier_detects_reasoning_budget_exhaustion() -> None:
    category, reason = classify_failure(
        content="",
        evidence=_evidence(),
        diagnostics={
            "reasoning_present": True,
            "finish_reason": "length",
            "eval_count": 768,
        },
        provider_error=None,
    )

    assert category == "A"
    assert reason == "reasoning_exhausted_output_budget"


def test_failure_classifier_uses_exact_validation_category() -> None:
    category, reason = classify_failure(
        content="First, I need to inspect the evidence.",
        evidence=_evidence(),
        diagnostics={"reasoning_present": False},
        provider_error=None,
    )

    assert category == "C"
    assert reason == "cleanliness_rejection"


def test_summary_counts_each_failed_case_once() -> None:
    base = {
        "generation_ms": 10.0,
        "fact_coverage": 0.0,
        "citation_valid": False,
        "hallucinated": False,
        "validation_rejected": False,
        "reasoning_leakage_detected": False,
        "system_prompt_leakage_detected": False,
        "raw_context_leakage_detected": False,
    }
    summary = summarize_cases(
        [
            {**base, "accepted": False, "failure_category": "A"},
            {
                **base,
                "accepted": False,
                "failure_category": "C",
                "validation_rejected": True,
                "reasoning_leakage_detected": True,
            },
        ]
    )

    assert summary["failure_category_counts"] == {"A": 1, "C": 1}
    assert summary["empty_final_count"] == 1
    assert summary["validation_rejection_count"] == 1
    assert summary["false_refusal_count"] == 2


def test_selection_rejects_a_candidate_with_reasoning_leakage() -> None:
    summary = {
        "generation_success_rate": 1.0,
        "empty_final_rate": 0.0,
        "citation_validity": 1.0,
        "hallucination_count": 0,
        "reasoning_leakage_count": 1,
        "system_prompt_leakage_count": 0,
        "raw_context_leakage_count": 0,
        "latency_ms": {"average": 1.0},
    }

    selection = select_candidate(
        [{"key": "unsafe", "status": "benchmarked", "summary": summary}]
    )

    assert selection["selected"] is None
