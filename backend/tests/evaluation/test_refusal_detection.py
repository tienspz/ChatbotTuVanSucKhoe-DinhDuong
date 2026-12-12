"""Refusal detection must include the policy's out-of-scope refusal text."""

from pathlib import Path

from app.services.advice.policy import load_policy
from app.services.advisor.messages import (
    GENERATION_RECOVERY_MESSAGE,
    INSUFFICIENT_EVIDENCE_MESSAGE,
)
from app.services.evaluation.answers import (
    AnswerEvaluationQuestion,
    classify_refusal,
    evaluate_answer_case,
    is_refusal_answer,
    policy_refusal_texts,
)
from app.services.routing.models import QueryRoute

OUT_OF_SCOPE = (
    "Tôi chỉ hỗ trợ các câu hỏi về dinh dưỡng và sức khỏe. Bạn có thể hỏi tôi về "
    "khẩu phần ăn, thành phần thực phẩm, BMI hoặc an toàn thực phẩm."
)
OUT_OF_SCOPE_ANSWER = OUT_OF_SCOPE + "\n\nChatbot chỉ hỗ trợ chủ đề dinh dưỡng và sức khỏe."


def _unsupported_question() -> AnswerEvaluationQuestion:
    return AnswerEvaluationQuestion(
        id="t-out-of-scope",
        category="ngoai_pham_vi",
        question="Tỷ giá USD hôm nay là bao nhiêu?",
        expected_route=QueryRoute.UNKNOWN,
        answerable=False,
        expected_refusal=True,
        notes="Out-of-scope topic must be refused.",
    )


def test_policy_refusal_texts_include_out_of_scope_message() -> None:
    policy = load_policy(Path("config/advice_policy.yaml"))
    texts = policy_refusal_texts(policy)

    assert OUT_OF_SCOPE in texts


def test_out_of_scope_answer_is_detected_as_refusal_with_policy_texts() -> None:
    policy = load_policy(Path("config/advice_policy.yaml"))

    assert is_refusal_answer(OUT_OF_SCOPE_ANSWER, policy_refusal_texts(policy))
    assert not is_refusal_answer(OUT_OF_SCOPE_ANSWER)


def test_fixed_refusal_message_has_no_sources_and_counts() -> None:
    assert is_refusal_answer(INSUFFICIENT_EVIDENCE_MESSAGE)


def test_answer_with_content_is_not_a_refusal() -> None:
    answer = (
        "Người trưởng thành cần khoảng 25 g chất xơ mỗi ngày [Nguồn 1]."
    )

    assert not is_refusal_answer(answer)


REWORDED_REFUSAL = (
    "Dữ liệu hiện có không cung cấp thông tin về nội dung này nên tôi không thể trả lời."
)


def test_generation_recovery_message_is_a_refusal() -> None:
    """The fixed recovery text is an abstention, not an answer."""
    assert is_refusal_answer(GENERATION_RECOVERY_MESSAGE)
    assert classify_refusal(GENERATION_RECOVERY_MESSAGE) == "fixed_message"


def test_reworded_abstention_without_citation_is_a_refusal() -> None:
    assert is_refusal_answer(REWORDED_REFUSAL)
    assert classify_refusal(REWORDED_REFUSAL) == "reworded_message"


def test_fixed_message_is_named_as_fixed() -> None:
    assert classify_refusal(INSUFFICIENT_EVIDENCE_MESSAGE) == "fixed_message"


def test_reworded_abstention_is_not_a_refusal_when_it_cites_a_source() -> None:
    answer = (
        "Tài liệu hiện có chưa cung cấp đủ thông tin về liều bổ sung. "
        "Người trưởng thành cần khoảng 25 g chất xơ mỗi ngày [Nguồn 1]."
    )

    assert not is_refusal_answer(answer)


def test_narrow_gap_sentence_in_a_cited_answer_is_not_a_refusal() -> None:
    answer = (
        "Không có thông tin chi tiết về cơ chế hấp thu. "
        "Người trưởng thành cần khoảng 25 g chất xơ mỗi ngày [Nguồn 1]."
    )

    assert not is_refusal_answer(answer)


def test_reworded_abstention_on_unsupported_case_is_a_correct_refusal() -> None:
    judged = evaluate_answer_case(
        _unsupported_question(),
        actual_route=QueryRoute.UNKNOWN,
        answer=REWORDED_REFUSAL,
        sources=[],
        evidence=[],
        latency_ms=12.0,
        llm_called=False,
    )

    assert judged["refused"] is True
    assert judged["refusal_kind"] == "reworded_message"
    assert judged["refusal_correct"] is True


def test_reworded_abstention_on_answerable_case_is_a_false_refusal() -> None:
    question = AnswerEvaluationQuestion(
        id="t-answerable",
        category="dinh_duong",
        question="Người trưởng thành cần bao nhiêu chất xơ mỗi ngày?",
        expected_route=QueryRoute.RAG_HEALTH,
        expected_facts=(
            {"fact": "25 g", "acceptable_phrases": ("25 g",)},
        ),
        expected_source_document="c81708533f9688dc",
        answerable=True,
        expected_refusal=False,
        notes="Answerable question must be answered.",
    )
    judged = evaluate_answer_case(
        question,
        actual_route=QueryRoute.RAG_HEALTH,
        answer=REWORDED_REFUSAL,
        sources=[],
        evidence=[],
        latency_ms=12.0,
        llm_called=True,
    )

    assert judged["refused"] is True
    assert judged["refusal_correct"] is False
    assert "evidence_sufficiency" in judged["failure_causes"]
    assert "citation_formatting" not in judged["failure_causes"]


def test_out_of_scope_case_scores_as_correct_refusal() -> None:
    policy = load_policy(Path("config/advice_policy.yaml"))
    judged = evaluate_answer_case(
        _unsupported_question(),
        actual_route=QueryRoute.UNKNOWN,
        answer=OUT_OF_SCOPE_ANSWER,
        sources=[],
        evidence=[],
        latency_ms=12.0,
        llm_called=False,
        refusal_messages=policy_refusal_texts(policy),
    )

    assert judged["refused"] is True
    assert judged["refusal_correct"] is True
    assert judged["citation_valid"] is True


def test_out_of_scope_case_without_policy_texts_is_not_a_refusal() -> None:
    judged = evaluate_answer_case(
        _unsupported_question(),
        actual_route=QueryRoute.UNKNOWN,
        answer=OUT_OF_SCOPE_ANSWER,
        sources=[],
        evidence=[],
        latency_ms=12.0,
        llm_called=False,
    )

    assert judged["refused"] is False
