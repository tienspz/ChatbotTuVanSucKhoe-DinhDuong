"""Citation scoring: one contract rule set, three separate match signals."""

from app.services.advisor.messages import INSUFFICIENT_EVIDENCE_MESSAGE
from app.services.evaluation.answers import (
    AnswerEvaluationQuestion,
    evaluate_answer_case,
)
from app.services.routing.models import QueryRoute


def _question(**overrides: object) -> AnswerEvaluationQuestion:
    data: dict[str, object] = {
        "id": "q-1",
        "category": "dinh_duong_co_ban",
        "question": "Lượng đường tự do tối đa nên chiếm bao nhiêu phần trăm?",
        "expected_route": "RAG_HEALTH",
        "expected_facts": [
            {"fact": "10 percent", "acceptable_phrases": ["10 percent"]}
        ],
        "expected_source_document": "doc-a",
        "expected_page": 19,
        "expected_provenance": "official_document",
        "answerable": True,
        "expected_refusal": False,
        "notes": "WHO free sugars < 10 percent (p19)",
    }
    data.update(overrides)
    return AnswerEvaluationQuestion.model_validate(data)


def _source(document_id: str = "doc-a", page: int | None = 19) -> dict[str, object]:
    return {
        "document_id": document_id,
        "title": "Guidance",
        "page_number": page,
        "source_url": "https://example.test/guidance.pdf",
        "version": "2019",
        "provenance_type": "official_document",
    }


def _judge(
    question: AnswerEvaluationQuestion,
    *,
    answer: str = "Giữ dưới 10 percent năng lượng [Nguồn 1].",
    sources: list[dict[str, object]] | None = None,
) -> dict[str, object]:
    selected = [_source()] if sources is None else sources
    return evaluate_answer_case(
        question,
        actual_route=QueryRoute.RAG_HEALTH,
        answer=answer,
        sources=selected,
        evidence=selected,
        latency_ms=10,
        llm_called=True,
    )


def test_contract_reference_document_and_page_all_pass() -> None:
    result = _judge(_question())

    assert result["citation_contract_valid"] is True
    assert result["citation_has_reference"] is True
    assert result["citation_document_match"] is True
    assert result["citation_page_match"] is True
    assert result["citation_valid"] is True
    assert result["citation_violations"] == []


def test_page_within_one_page_still_matches() -> None:
    result = _judge(_question(), sources=[_source(page=20)])

    assert result["citation_document_match"] is True
    assert result["citation_page_match"] is True
    assert result["citation_valid"] is True


def test_page_two_pages_away_fails_only_the_page_signal() -> None:
    result = _judge(_question(), sources=[_source(page=22)])

    assert result["citation_contract_valid"] is True
    assert result["citation_has_reference"] is True
    assert result["citation_document_match"] is True
    assert result["citation_page_match"] is False
    assert result["citation_valid"] is False
    assert "expected_page_missing" in result["citation_violations"]


def test_wrong_page_gets_its_own_failure_label() -> None:
    result = _judge(_question(), sources=[_source(page=22)])

    assert "citation_page" in result["failure_causes"]
    assert "citation_formatting" not in result["failure_causes"]


def test_wrong_document_keeps_the_contract_valid() -> None:
    result = _judge(_question(), sources=[_source(document_id="doc-b")])

    assert result["citation_contract_valid"] is True
    assert result["citation_has_reference"] is True
    assert result["citation_document_match"] is False
    assert result["citation_page_match"] is None
    assert result["citation_valid"] is False
    assert "expected_document_missing" in result["citation_violations"]


def test_missing_reference_breaks_the_contract() -> None:
    result = _judge(_question(), answer="Giữ dưới 10 percent năng lượng.")

    assert result["citation_has_reference"] is False
    assert result["citation_contract_valid"] is False
    assert result["citation_valid"] is False
    assert "missing_citation_reference" in result["citation_violations"]
    assert "citation_formatting" in result["failure_causes"]
    assert "citation_page" not in result["failure_causes"]


def test_refusal_with_source_is_a_behaviour_flag() -> None:
    question = _question(
        expected_facts=[],
        expected_source_document=None,
        expected_page=None,
        expected_provenance=None,
        answerable=False,
        expected_refusal=True,
    )

    result = _judge(question, answer=INSUFFICIENT_EVIDENCE_MESSAGE, sources=[_source()])

    assert result["refused"] is True
    assert result["refusal_with_source"] is True
    assert "refusal_contains_source" not in result["citation_violations"]
    assert result["citation_contract_valid"] is True
    assert result["citation_valid"] is True
    assert "refusal_behavior" in result["failure_causes"]


def test_refusal_without_source_has_no_behaviour_flag() -> None:
    question = _question(
        expected_facts=[],
        expected_source_document=None,
        expected_page=None,
        expected_provenance=None,
        answerable=False,
        expected_refusal=True,
    )

    result = _judge(question, answer=INSUFFICIENT_EVIDENCE_MESSAGE, sources=[])

    assert result["refusal_with_source"] is False
    assert result["failure_causes"] == []
