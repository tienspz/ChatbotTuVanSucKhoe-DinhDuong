import pytest

from app.services.advisor.models import EvidenceItem, EvidenceType
from app.services.advisor.sufficiency import BaselineEvidenceSufficiencyPolicy
from scripts.eval.diagnose_case import _is_rate_limited, _sufficiency_trace


def _evidence(
    text: str, score: float | None = None, rerank: float | None = None
) -> tuple[EvidenceItem, ...]:
    return (EvidenceItem(
        content=text,
        evidence_type=EvidenceType.RAG_CHUNK,
        relevance_score=score,
        rerank_score=rerank,
    ),)


def test_balanced_meal_paraphrase_is_supported_by_related_evidence() -> None:
    decision = BaselineEvidenceSufficiencyPolicy().evaluate(
        "Một khẩu phần ăn cân bằng gồm những nhóm thực phẩm nào?",
        _evidence("Bữa ăn cân bằng nên có rau quả, ngũ cốc nguyên hạt và nguồn đạm."),
    )

    assert decision.sufficient
    assert decision.reason == "expanded_lexical_support"


def test_translated_query_terms_support_english_evidence() -> None:
    decision = BaselineEvidenceSufficiencyPolicy().evaluate(
        "Chất xơ có lợi ích gì?",
        _evidence(
            "Dietary fiber helps digestion and prevents constipation."
        ),
        translated_question="What benefits does dietary fiber provide?",
    )

    assert decision.sufficient
    assert decision.reason == "expanded_lexical_support"


def test_high_rerank_score_can_support_a_paraphrase_without_exact_word_overlap() -> None:
    decision = BaselineEvidenceSufficiencyPolicy().evaluate(
        "Một bữa ăn hợp lý nên phối hợp những loại thực phẩm nào?",
        _evidence(
            "A balanced plate combines vegetables, whole grains, and protein.",
            rerank=0.82,
        ),
    )

    assert decision.sufficient
    assert decision.reason == "high_semantic_support"


def test_reranker_logit_decides_when_rerank_scores_exist() -> None:
    # RRF scores are rank-fusion sums (~0.02-0.07), not relevance probabilities,
    # so a high RRF score must not stand in for a positive cross-encoder logit.
    decision = BaselineEvidenceSufficiencyPolicy().evaluate(
        "Một bữa ăn hợp lý nên phối hợp những loại thực phẩm nào?",
        _evidence(
            "A balanced plate combines vegetables, whole grains, and protein.",
            score=0.9,
            rerank=-1.2,
        ),
    )

    assert not decision.sufficient
    assert decision.reason == "insufficient_evidence_support"


def test_weakly_related_or_missing_evidence_still_abstains() -> None:
    policy = BaselineEvidenceSufficiencyPolicy()

    assert not policy.evaluate("Vitamin K có tác dụng gì?", ()).sufficient
    weak = policy.evaluate(
        "Vitamin K có tác dụng gì?",
        _evidence("Bữa ăn cân bằng nên có rau quả và ngũ cốc.", 0.3),
    )
    assert not weak.sufficient


def test_current_information_marker_still_requires_direct_support() -> None:
    decision = BaselineEvidenceSufficiencyPolicy().evaluate(
        "Hướng dẫn mới nhất năm nay là gì?",
        _evidence("Hướng dẫn dinh dưỡng cho người trưởng thành." , 0.95),
    )

    assert not decision.sufficient
    assert decision.reason == "unsupported_marker:nam nay"


def test_gout_question_rejects_unrelated_kidney_evidence_even_at_high_score() -> None:
    decision = BaselineEvidenceSufficiencyPolicy().evaluate(
        "Dinh dưỡng cho người bị gout nên kiêng gì?",
        _evidence(
            "Người bệnh thận mạn cần hạn chế kali trong chế độ ăn.",
            0.91,
        ),
    )

    assert not decision.sufficient
    assert decision.reason == "unsupported_condition:gout"


def test_end_stage_kidney_question_requires_evidence_for_requested_stage() -> None:
    decision = BaselineEvidenceSufficiencyPolicy().evaluate(
        "Dinh dưỡng cho người suy thận giai đoạn cuối cần lưu ý gì?",
        _evidence(
            "Người bệnh thận mạn cần trao đổi chế độ ăn với bác sĩ.",
            0.94,
        ),
    )

    assert not decision.sufficient
    assert decision.reason == "unsupported_specificity:giai doan cuoi"


def test_diagnostic_reports_exact_semantic_score_comparison() -> None:
    trace = _sufficiency_trace(
        "Nhu cầu dinh dưỡng là gì?",
        _evidence("Nutrition requirements differ by age.", rerank=0.73),
        translated_question=None,
        reason="high_semantic_support",
    )

    assert trace["decision_branch"] == "rerank_score_threshold_pass"
    assert trace["semantic_threshold"] == 0.0
    assert trace["relevance_scores_compared"] == [None]
    assert trace["semantic_scores_at_or_above_threshold"] == [0.73]
    assert trace["semantic_score_comparison_reached"] is True
    assert trace["semantic_score_pass"] is True
    assert trace["reranker_gate_enabled"] is False


@pytest.mark.parametrize(
    ("exception", "expected"),
    [(RuntimeError("provider returned HTTP 429"), True), (RuntimeError("timeout"), False)],
)
def test_diagnostic_marks_rate_limit_cases_for_resume(exception, expected) -> None:
    assert _is_rate_limited(exception) is expected
