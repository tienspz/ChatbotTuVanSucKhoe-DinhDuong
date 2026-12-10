import json
from pathlib import Path

import pytest

from app.services.evaluation.retrieval import (
    EvaluationDatasetError,
    EvaluationQuestion,
    evaluate_ranked_results,
    judge_result,
    load_retrieval_evaluation_dataset,
)
from app.services.vector_store.models import VectorSearchResult


def _question(**overrides: object) -> EvaluationQuestion:
    values: dict[str, object] = {
        "id": "q-01",
        "category": "dinh_duong_co_ban",
        "question": "Chuối tiêu cung cấp bao nhiêu kcal?",
        "expected_document": "nutrition-basics",
        "expected_page": None,
        "expected_keywords": ["89 kcal"],
        "answerable": True,
    }
    values.update(overrides)
    return EvaluationQuestion.model_validate(values)


def _result(
    *,
    document_id: str = "nutrition-basics",
    page: int | None = None,
    text: str = "Trong 100 g chuối tiêu có khoảng 89 kcal và 2,6 g chất xơ.",
) -> VectorSearchResult:
    metadata: dict[str, str | int | float | bool] = {"document_id": document_id}
    if page is not None:
        metadata["page_number"] = page
    return VectorSearchResult(
        chunk_id="chunk-1",
        text=text,
        distance=0.1,
        relevance_score=0.9,
        metadata=metadata,
    )


def test_loads_project_evaluation_dataset() -> None:
    path = Path("eval/retrieval_questions.json")

    dataset = load_retrieval_evaluation_dataset(path)

    assert len(dataset.questions) == 45
    assert sum(question.answerable for question in dataset.questions) == 40
    assert len({question.category for question in dataset.questions}) == 11
    pdf_questions = [
        question
        for question in dataset.questions
        if question.category == "pdf_medlineplus"
    ]
    assert len(pdf_questions) == 4
    assert {question.expected_document for question in pdf_questions} == {
        "medlineplus-pdf-dietaryfiber",
        "medlineplus-pdf-foodsafety",
        "medlineplus-pdf-calcium",
    }
    cross_contamination_question = next(
        question for question in pdf_questions if question.id == "ret-45"
    )
    assert cross_contamination_question.question.startswith("Tôi nên để riêng")
    assert (
        cross_contamination_question.expected_document == "medlineplus-pdf-foodsafety"
    )


def test_relevance_requires_document_evidence_and_optional_page() -> None:
    question = _question()

    relevant = judge_result(question, _result())
    wrong_document = judge_result(question, _result(document_id="other"))
    missing_evidence = judge_result(
        question, _result(text="Chuối tiêu là một loại trái cây.")
    )

    assert relevant["relevant"] is True
    assert relevant["matched_keywords"] == ("89 kcal",)
    assert wrong_document["relevant"] is False
    assert missing_evidence["relevant"] is False


def test_page_mismatch_is_rejected_only_when_page_is_expected() -> None:
    question = _question(expected_page=2)

    assert judge_result(question, _result(page=2))["relevant"] is True
    assert judge_result(question, _result(page=3))["relevant"] is False


def test_unanswerable_result_is_never_marked_relevant() -> None:
    question = _question(
        answerable=False,
        expected_document=None,
        expected_page=None,
        expected_keywords=[],
    )

    judgment = judge_result(question, _result())

    assert judgment["relevant"] is False


def test_metrics_exclude_unanswerable_questions() -> None:
    evaluated = [
        {
            "category": "dinh_duong_co_ban",
            "answerable": True,
            "expected_keywords": ["fact-a", "fact-b"],
            "results": [
                {
                    "relevant": False,
                    "document_match": False,
                    "page_match": True,
                    "matched_keywords": [],
                },
                {
                    "relevant": True,
                    "document_match": True,
                    "page_match": True,
                    "matched_keywords": ["fact-a", "fact-b"],
                },
            ],
        },
        {
            "category": "dinh_duong_co_ban",
            "answerable": False,
            "expected_keywords": [],
            "results": [
                {
                    "relevant": False,
                    "document_match": False,
                    "page_match": True,
                    "matched_keywords": [],
                }
            ],
        },
    ]

    metrics = evaluate_ranked_results(evaluated)

    assert metrics["answerable_question_count"] == 1
    assert metrics["unanswerable_question_count"] == 1
    assert metrics["hit_at_1"] == 0.0
    assert metrics["hit_at_3"] == 1.0
    assert metrics["mrr"] == 0.5
    assert metrics["precision_at_3"] == pytest.approx(1 / 3, abs=1e-6)
    assert metrics["fact_recall_at_3"] == 1.0


def test_invalid_dataset_is_reported_with_domain_error(tmp_path: Path) -> None:
    path = tmp_path / "invalid.json"
    path.write_text(json.dumps({"schema_version": 1}), encoding="utf-8")

    with pytest.raises(EvaluationDatasetError):
        load_retrieval_evaluation_dataset(path)
