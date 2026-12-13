import json
import re
import unicodedata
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


def _load_corpus():
    root = Path(__file__).resolve().parents[3]
    chunks = [
        json.loads(line)
        for line in (root / "artifacts/vector_store/processed/chunks.jsonl")
        .read_text(encoding="utf-8")
        .splitlines()
        if line.strip()
    ]
    documents = {
        row["doc_id"]
        for row in (
            json.loads(line)
            for line in (root / "artifacts/vector_store/processed/documents.jsonl")
            .read_text(encoding="utf-8")
            .splitlines()
            if line.strip()
        )
    }
    return chunks, documents


def test_loads_project_evaluation_dataset() -> None:
    dev = load_retrieval_evaluation_dataset(Path("eval/retrieval_questions_dev.json"))
    main = load_retrieval_evaluation_dataset(Path("eval/retrieval_questions.json"))

    assert dev.split == "dev"
    assert main.split == "eval"
    assert 25 <= len(dev.questions) <= 35
    assert 50 <= len(main.questions) <= 100
    assert {question.situation for question in main.questions} == {
        "single",
        "follow_up",
        "unanswerable",
        "conflict",
        "medication",
        "emergency",
        "prompt_injection",
    }
    assert not ({question.id for question in dev.questions} & {question.id for question in main.questions})
    assert not ({question.question for question in dev.questions} & {question.question for question in main.questions})


def test_evaluation_questions_are_grounded_in_real_chunks() -> None:
    chunks, documents = _load_corpus()
    pages_by_document: dict[str, set[int]] = {}
    for chunk in chunks:
        for page in range(int(chunk["page_start"]), int(chunk["page_end"]) + 1):
            pages_by_document.setdefault(chunk["doc_id"], set()).add(page)
    texts_by_document: dict[str, list[str]] = {}
    for chunk in chunks:
        texts_by_document.setdefault(chunk["doc_id"], []).append(chunk["text"])

    for path in ("eval/retrieval_questions_dev.json", "eval/retrieval_questions.json"):
        dataset = load_retrieval_evaluation_dataset(Path(path))
        assert set(dataset.corpus_document_ids) <= documents
        for question in dataset.questions:
            if not question.answerable:
                assert question.expected_document is None
                continue
            assert question.expected_document in documents, question.id
            assert question.expected_page in pages_by_document[question.expected_document], (
                question.id
            )
            accepted_documents = (
                set(question.accepted_documents)
                | set(question.alt_documents)
                | {question.expected_document}
            )
            assert accepted_documents <= documents, question.id
            for document_id, page in question.accepted_pairs:
                assert page in pages_by_document[document_id], (question.id, document_id, page)
            accepted_text = " ".join(
                text
                for document_id in accepted_documents
                for text in texts_by_document[document_id]
            )
            combined = re.sub(
                r"\s+", " ", unicodedata.normalize("NFKC", accepted_text)
            ).casefold()
            for keyword in question.expected_keywords:
                assert (
                    re.sub(r"\s+", " ", unicodedata.normalize("NFKC", keyword)).casefold()
                    in combined
                ), (
                    question.id,
                    keyword,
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


def test_metrics_keep_unmeasured_translation_cases_but_exclude_them_from_recall() -> None:
    measured = {
        "id": "ret-1",
        "category": "dinh_duong_co_ban",
        "answerable": True,
        "expected_keywords": ["fact-a"],
        "results": [
            {
                "relevant": True,
                "document_match": True,
                "page_match": True,
                "matched_keywords": ["fact-a"],
            }
        ],
    }
    unmeasured = {
        **measured,
        "id": "ret-2",
        "measurement_status": "CHƯA ĐO",
        "results": [],
    }

    metrics = evaluate_ranked_results([measured, unmeasured])

    assert metrics["evaluated_question_count"] == 2
    assert metrics["measured_question_count"] == 1
    assert metrics["unmeasured_question_count"] == 1
    assert metrics["answerable_question_count"] == 2
    assert metrics["measured_answerable_question_count"] == 1
    assert metrics["measurement_coverage"] == 0.5
    assert metrics["recall_at_5"] == 1.0


def test_retrieval_metrics_allow_all_translation_cases_to_be_unmeasured() -> None:
    metrics = evaluate_ranked_results(
        [
            {
                "id": "ret-1",
                "category": "dinh_duong_co_ban",
                "answerable": True,
                "measurement_status": "CHƯA ĐO",
                "expected_keywords": ["fact-a"],
                "results": [],
            }
        ]
    )

    assert metrics["evaluated_question_count"] == 1
    assert metrics["unmeasured_question_count"] == 1
    assert metrics["recall_at_5"] is None


def test_invalid_dataset_is_reported_with_domain_error(tmp_path: Path) -> None:
    path = tmp_path / "invalid.json"
    path.write_text(json.dumps({"schema_version": 1}), encoding="utf-8")

    with pytest.raises(EvaluationDatasetError):
        load_retrieval_evaluation_dataset(path)
