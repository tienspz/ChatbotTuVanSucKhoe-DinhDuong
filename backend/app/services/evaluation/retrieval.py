"""Provider-independent relevance rules and metrics for retrieval evaluation."""

import json
import math
import re
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from app.services.vector_store.models import VectorSearchResult


class EvaluationDatasetError(ValueError):
    """Raised when a retrieval evaluation dataset is invalid."""


class EvaluationQuestion(BaseModel):
    """One human-authored query and its evidence reference."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str = Field(min_length=1)
    category: str = Field(min_length=1)
    question: str = Field(min_length=1)
    expected_document: str | None
    expected_page: int | None = Field(default=None, ge=1)
    expected_keywords: tuple[str, ...]
    answerable: bool
    # Optional enrichment used by the PDF-only (`app.rag`) evaluation splits.
    situation: str | None = None
    history: tuple[dict[str, str], ...] = ()
    alt_documents: tuple[str, ...] = ()
    accepted_pages: tuple[int, ...] = ()
    accepted_documents: tuple[str, ...] = ()
    accepted_pairs: tuple[tuple[str, int], ...] = ()
    expected_conflict: tuple[str, ...] = ()

    @model_validator(mode="after")
    def validate_evidence_reference(self) -> "EvaluationQuestion":
        if self.answerable and not self.expected_document:
            raise ValueError("answerable questions require expected_document")
        if self.answerable and not self.expected_keywords:
            raise ValueError("answerable questions require expected_keywords")
        if not self.answerable and self.expected_document is not None:
            raise ValueError("unanswerable questions must not name an indexed document")
        if self.accepted_pairs and not all(
            isinstance(pair, (tuple, list)) and len(pair) == 2 for pair in self.accepted_pairs
        ):
            raise ValueError("accepted_pairs must be (doc_id, page) pairs")
        return self


class RetrievalEvaluationDataset(BaseModel):
    """Versioned collection of retrieval evaluation questions."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    schema_version: int = Field(ge=1)
    name: str = Field(min_length=1)
    description: str = Field(min_length=1)
    corpus_document_ids: tuple[str, ...] = Field(min_length=1)
    questions: tuple[EvaluationQuestion, ...] = Field(min_length=1)
    split: str = "eval"

    @model_validator(mode="after")
    def validate_unique_question_ids(self) -> "RetrievalEvaluationDataset":
        identifiers = [item.id.casefold() for item in self.questions]
        if len(identifiers) != len(set(identifiers)):
            raise ValueError("evaluation question ids must be unique")
        corpus = set(self.corpus_document_ids)
        unknown_documents = {
            item.expected_document
            for item in self.questions
            if item.expected_document is not None
            and item.expected_document not in corpus
        }
        if unknown_documents:
            raise ValueError(
                "expected_document is outside corpus_document_ids: "
                + ", ".join(sorted(unknown_documents))
            )
        return self


def load_retrieval_evaluation_dataset(
    dataset_path: Path,
) -> RetrievalEvaluationDataset:
    """Load and strictly validate one UTF-8 JSON evaluation dataset."""
    try:
        payload = json.loads(dataset_path.read_text(encoding="utf-8-sig"))
        return RetrievalEvaluationDataset.model_validate(payload)
    except (OSError, json.JSONDecodeError, ValidationError) as exc:
        raise EvaluationDatasetError(
            f"Invalid retrieval evaluation dataset '{dataset_path}': {exc}"
        ) from exc


def judge_result(
    question: EvaluationQuestion,
    result: VectorSearchResult,
) -> dict[str, Any]:
    """Judge a chunk using document, optional page, and literal evidence phrases."""
    accepted_documents = set(question.alt_documents) | set(question.accepted_documents)
    if question.expected_document:
        accepted_documents.add(question.expected_document)
    document_id = result.metadata.get("document_id")
    document_match = question.answerable and document_id in accepted_documents
    if question.accepted_pairs:
        # A page listed as evidence for this question counts as a document match
        # even when it is not the primary gold document.
        result_page_value = result.metadata.get("page_number")
        page_end_value = result.metadata.get("page_end")
        if result_page_value is not None:
            low = int(result_page_value)
            high = int(page_end_value) if page_end_value is not None else low
            for doc, page in question.accepted_pairs:
                if doc == document_id and low <= int(page) <= high:
                    document_match = True
                    break
    result_page = result.metadata.get("page_number")
    page_end = result.metadata.get("page_end")
    pages = set(question.accepted_pages)
    if question.expected_page is not None:
        pages.add(question.expected_page)
    covered_by_pairs = any(
        doc == document_id
        and result_page is not None
        and (
            int(result_page) <= int(page) <= (int(page_end) if page_end is not None else int(result_page))
        )
        for doc, page in question.accepted_pairs
    )
    if covered_by_pairs or not pages or document_id in question.alt_documents:
        page_match = True
    elif result_page is None:
        page_match = False
    elif page_end is None:
        page_match = int(result_page) in pages
    else:
        page_match = any(int(result_page) <= page <= int(page_end) for page in pages)
    normalized_text = _normalize_text(result.text)
    matched_keywords = tuple(
        keyword
        for keyword in question.expected_keywords
        if _normalize_text(keyword) in normalized_text
    )
    relevant = bool(document_match and page_match and matched_keywords)
    return {
        "relevant": relevant,
        "document_match": document_match,
        "page_match": page_match,
        "matched_keywords": matched_keywords,
    }


def evaluate_ranked_results(
    evaluated_questions: list[dict[str, Any]],
    *,
    cutoffs: tuple[int, ...] = (1, 3, 5),
) -> dict[str, Any]:
    """Compute answerable-only ranking metrics and category summaries."""
    if not evaluated_questions:
        raise ValueError("At least one evaluated question is required")
    all_questions = evaluated_questions
    unmeasured = [
        item
        for item in all_questions
        if item.get("measurement_status") == "CHƯA ĐO"
    ]
    evaluated_questions = [
        item
        for item in all_questions
        if item.get("measurement_status") != "CHƯA ĐO"
    ]
    answerable = [item for item in evaluated_questions if item["answerable"]]

    metrics: dict[str, Any] = {
        "evaluated_question_count": len(all_questions),
        "measured_question_count": len(evaluated_questions),
        "unmeasured_question_count": len(unmeasured),
        "answerable_question_count": sum(
            item["answerable"] for item in all_questions
        ),
        "measured_answerable_question_count": len(answerable),
        "unanswerable_question_count": sum(
            not item["answerable"] for item in all_questions
        ),
        "measurement_coverage": round(
            len(evaluated_questions) / len(all_questions), 6
        ),
        "category_distribution": dict(
            sorted(Counter(item["category"] for item in all_questions).items())
        ),
    }
    if not answerable:
        for cutoff in cutoffs:
            metrics[f"hit_at_{cutoff}"] = None
            metrics[f"precision_at_{cutoff}"] = None
            metrics[f"fact_recall_at_{cutoff}"] = None
            metrics[f"recall_at_{cutoff}"] = None
            metrics[f"ndcg_at_{cutoff}"] = None
        metrics.update(mrr=None, by_category={}, by_situation={})
        return metrics
    for cutoff in cutoffs:
        metrics[f"hit_at_{cutoff}"] = _mean(
            1.0
            if any(result["relevant"] for result in item["results"][:cutoff])
            else 0.0
            for item in answerable
        )
        metrics[f"precision_at_{cutoff}"] = _mean(
            sum(result["relevant"] for result in item["results"][:cutoff]) / cutoff
            for item in answerable
        )
        metrics[f"fact_recall_at_{cutoff}"] = _mean(
            _fact_recall(item, cutoff) for item in answerable
        )

    for cutoff in cutoffs:
        metrics[f"recall_at_{cutoff}"] = _mean(
            recall_at_k(
                [result["relevant"] for result in item["results"]], cutoff
            )
            for item in answerable
        )
        metrics[f"ndcg_at_{cutoff}"] = _mean(
            ndcg_at_k(
                [result["relevant"] for result in item["results"]], cutoff
            )
            for item in answerable
        )

    metrics["mrr"] = _mean(_reciprocal_rank(item) for item in answerable)
    metrics["by_category"] = _category_metrics(answerable)
    metrics["by_situation"] = _situation_metrics(answerable)
    return metrics


def recall_at_k(relevance: list[bool], k: int) -> float:
    """Binary recall@k: 1.0 when at least one relevant hit is inside the top-k."""
    if k <= 0:
        raise ValueError("k must be greater than zero")
    return 1.0 if any(relevance[:k]) else 0.0


def ndcg_at_k(relevance: list[bool], k: int) -> float:
    """Binary nDCG@k using log2(rank + 1) discounting."""
    if k <= 0:
        raise ValueError("k must be greater than zero")
    gains = [1.0 if flag else 0.0 for flag in relevance[:k]]
    dcg = sum(gain / math.log2(rank + 1) for rank, gain in enumerate(gains, start=1))
    ideal = sorted((1.0 if flag else 0.0 for flag in relevance), reverse=True)[:k]
    idcg = sum(gain / math.log2(rank + 1) for rank, gain in enumerate(ideal, start=1))
    if idcg == 0:
        return 0.0
    return round(dcg / idcg, 6)


def _situation_metrics(answerable: list[dict[str, Any]]) -> dict[str, Any]:
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for item in answerable:
        grouped[str(item.get("situation") or "unspecified")].append(item)
    return {
        situation: {
            "question_count": len(items),
            "recall_at_5": _mean(
                recall_at_k([result["relevant"] for result in item["results"]], 5)
                for item in items
            ),
            "mrr": _mean(_reciprocal_rank(item) for item in items),
        }
        for situation, items in sorted(grouped.items())
    }


def _category_metrics(answerable: list[dict[str, Any]]) -> dict[str, Any]:
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for item in answerable:
        grouped[item["category"]].append(item)
    return {
        category: {
            "question_count": len(items),
            "hit_at_5": _mean(
                1.0
                if any(result["relevant"] for result in item["results"][:5])
                else 0.0
                for item in items
            ),
            "mrr": _mean(_reciprocal_rank(item) for item in items),
            "fact_recall_at_5": _mean(_fact_recall(item, 5) for item in items),
        }
        for category, items in sorted(grouped.items())
    }


def _reciprocal_rank(item: dict[str, Any]) -> float:
    for rank, result in enumerate(item["results"], start=1):
        if result["relevant"]:
            return 1.0 / rank
    return 0.0


def _fact_recall(item: dict[str, Any], cutoff: int) -> float:
    expected = set(item["expected_keywords"])
    if not expected:
        return 0.0
    matched = {
        keyword
        for result in item["results"][:cutoff]
        if result["document_match"] and result["page_match"]
        for keyword in result["matched_keywords"]
    }
    return len(matched & expected) / len(expected)


def _normalize_text(value: str) -> str:
    normalized = unicodedata.normalize("NFKC", value).casefold()
    return re.sub(r"\s+", " ", normalized).strip()


def _mean(values: Any) -> float:
    items = list(values)
    return round(sum(items) / len(items), 6)
