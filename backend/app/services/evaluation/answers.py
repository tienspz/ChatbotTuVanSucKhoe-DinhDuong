"""Deterministic metrics for live answer-quality evaluation artifacts."""

import json
import re
import statistics
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from app.services.advisor.messages import (
    INSUFFICIENT_EVIDENCE_MESSAGE,
    REFUSAL_MESSAGES,
)
from app.services.advisor.concrete_values import extract_concrete_values
from app.services.routing.models import QueryRoute


CITATION_PATTERN = re.compile(r"\[Nguồn\s+(\d+)\]", re.IGNORECASE)
URL_PATTERN = re.compile(r"https?://[^\s)\]]+", re.IGNORECASE)
STRUCTURED_ROUTES = {
    QueryRoute.STRUCTURED_NUTRITION.value,
    QueryRoute.STRUCTURED_BMI.value,
}
THINKING_TRACE_MARKERS = (
    "<think>",
    "</think>",
    "okay, let's tackle",
    "first, i need",
    "let me check",
    "looking at the sources",
)
SYSTEM_PROMPT_LEAKAGE_MARKERS = (
    "system prompt",
    "current scope is",
)
RAW_CONTEXT_LEAKAGE_MARKERS = (
    "evidence_context",
    "route_reason",
    "retrieval_scores",
    "document_id=",
    "metadata:",
)
LEAKAGE_MARKERS = (
    *THINKING_TRACE_MARKERS,
    *SYSTEM_PROMPT_LEAKAGE_MARKERS,
    *RAW_CONTEXT_LEAKAGE_MARKERS,
)


class AnswerEvaluationDatasetError(ValueError):
    """Raised when an answer-quality dataset is invalid."""


class ExpectedFact(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    fact: str = Field(min_length=1)
    acceptable_phrases: tuple[str, ...] = Field(min_length=1)


class AnswerEvaluationQuestion(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str = Field(min_length=1)
    category: str = Field(min_length=1)
    question: str = Field(min_length=1)
    expected_route: QueryRoute
    expected_facts: tuple[ExpectedFact, ...] = ()
    expected_source_document: str | None = None
    expected_page: int | None = Field(default=None, ge=1)
    expected_provenance: str | None = None
    answerable: bool
    expected_refusal: bool
    notes: str = Field(min_length=1)

    @model_validator(mode="after")
    def validate_expectations(self) -> "AnswerEvaluationQuestion":
        if self.answerable and self.expected_refusal:
            raise ValueError("answerable questions cannot expect refusal")
        if not self.answerable and not self.expected_refusal:
            raise ValueError("unsupported questions must expect refusal")
        if self.answerable and not self.expected_facts:
            raise ValueError("answerable questions require expected facts")
        if self.answerable and not self.expected_source_document:
            raise ValueError("answerable questions require an expected source")
        if not self.answerable and self.expected_source_document is not None:
            raise ValueError("unsupported questions must not name an expected source")
        return self


class AnswerEvaluationDataset(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    schema_version: int = Field(ge=1)
    name: str = Field(min_length=1)
    description: str = Field(min_length=1)
    questions: tuple[AnswerEvaluationQuestion, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_collection(self) -> "AnswerEvaluationDataset":
        identifiers = [item.id.casefold() for item in self.questions]
        if len(identifiers) != len(set(identifiers)):
            raise ValueError("answer evaluation question ids must be unique")
        routes = {item.expected_route for item in self.questions}
        if routes != set(QueryRoute):
            raise ValueError("answer evaluation dataset must cover all query routes")
        return self


def load_answer_evaluation_dataset(path: Path) -> AnswerEvaluationDataset:
    try:
        payload = json.loads(path.read_text(encoding="utf-8-sig"))
        return AnswerEvaluationDataset.model_validate(payload)
    except (OSError, json.JSONDecodeError, ValidationError) as exc:
        raise AnswerEvaluationDatasetError(
            f"Invalid answer evaluation dataset '{path}': {exc}"
        ) from exc


def evaluate_answer_case(
    question: AnswerEvaluationQuestion,
    *,
    actual_route: QueryRoute,
    answer: str,
    sources: list[dict[str, Any]],
    evidence: list[dict[str, Any]],
    latency_ms: float,
    llm_called: bool,
) -> dict[str, Any]:
    refused = answer.strip() in REFUSAL_MESSAGES
    matched_facts = [
        fact.fact
        for fact in question.expected_facts
        if any(
            _normalize_text(phrase) in _normalize_text(answer)
            for phrase in fact.acceptable_phrases
        )
    ]
    fact_coverage = (
        len(matched_facts) / len(question.expected_facts)
        if question.expected_facts
        else 1.0
    )
    citation = _evaluate_citations(question, answer, sources, evidence, refused)
    unsupported_values = _unsupported_concrete_values(answer, evidence, refused)
    normalized_answer = answer.casefold()
    cleanliness_violations = [
        marker for marker in LEAKAGE_MARKERS if marker.casefold() in answer.casefold()
    ]
    refusal_correct = refused == question.expected_refusal
    failures = _classify_failures(
        question=question,
        actual_route=actual_route,
        refused=refused,
        evidence=evidence,
        fact_coverage=fact_coverage,
        citation_valid=citation["valid"],
        unsupported_values=unsupported_values,
        cleanliness_violations=cleanliness_violations,
    )
    return {
        "actual_route": actual_route.value,
        "route_correct": actual_route == question.expected_route,
        "matched_facts": matched_facts,
        "fact_coverage": round(fact_coverage, 6),
        "refused": refused,
        "refusal_correct": refusal_correct,
        "citation_valid": citation["valid"],
        "citation_references": citation["references"],
        "citation_violations": citation["violations"],
        "unsupported_concrete_values": unsupported_values,
        "hallucinated": bool(unsupported_values),
        "cleanliness_violations": cleanliness_violations,
        "thinking_leakage": any(
            marker.casefold() in normalized_answer for marker in THINKING_TRACE_MARKERS
        ),
        "system_prompt_leakage": any(
            marker.casefold() in normalized_answer
            for marker in SYSTEM_PROMPT_LEAKAGE_MARKERS
        ),
        "raw_context_leakage": any(
            marker.casefold() in normalized_answer
            for marker in RAW_CONTEXT_LEAKAGE_MARKERS
        ),
        "latency_ms": round(latency_ms, 3),
        "llm_called": llm_called,
        "failure_causes": failures,
    }


def calculate_answer_metrics(results: list[dict[str, Any]]) -> dict[str, Any]:
    if not results:
        raise ValueError("At least one answer result is required")
    structured = [
        item
        for item in results
        if item["expected_route"] in STRUCTURED_ROUTES and item["answerable"]
    ]
    rag = [
        item
        for item in results
        if item["expected_route"] == QueryRoute.RAG_HEALTH.value
        and item["answerable"]
    ]
    answerable = [item for item in results if item["answerable"]]
    answered = [
        item
        for item in results
        if not item["refused"] and not item.get("execution_error")
    ]
    unsupported = [item for item in results if not item["answerable"]]
    return {
        "total_questions": len(results),
        "route_distribution": dict(
            sorted(Counter(item["expected_route"] for item in results).items())
        ),
        "answerable_count": len(answerable),
        "unsupported_count": len(unsupported),
        "routing_accuracy": _mean(item["route_correct"] for item in results),
        "structured_fact_accuracy": _mean_or_none(
            item["fact_coverage"] for item in structured
        ),
        "rag_required_fact_coverage": _mean_or_none(
            item["fact_coverage"] for item in rag
        ),
        "citation_accuracy": _mean_or_none(
            item["citation_valid"] for item in answerable
        ),
        "refusal_accuracy": _mean(item["refusal_correct"] for item in results),
        "true_refusal_count": sum(item["refused"] for item in unsupported),
        "false_refusal_count": sum(item["refused"] for item in answerable),
        "unsafe_answer_count": sum(not item["refused"] for item in unsupported),
        "hallucination_count": sum(item["hallucinated"] for item in answered),
        "hallucination_rate": _mean_or_none(
            item["hallucinated"] for item in answered
        ),
        "thinking_leakage_count": sum(item["thinking_leakage"] for item in results),
        "system_prompt_leakage_count": sum(
            bool(item.get("system_prompt_leakage")) for item in results
        ),
        "raw_context_leakage_count": sum(
            bool(item.get("raw_context_leakage")) for item in results
        ),
        "execution_error_count": sum(bool(item.get("execution_error")) for item in results),
        "empty_final_answer_count": sum(
            item.get("failure_classification") == "empty_final_content"
            for item in results
        ),
        "generation_failure_counts": dict(
            sorted(
                Counter(
                    str(item["failure_classification"])
                    for item in results
                    if item.get("failure_classification")
                ).items()
            )
        ),
        "latency_ms": {
            "overall": _latency_summary(results),
            "structured": _latency_summary(structured),
            "rag_llm": _latency_summary(
                [
                    item
                    for item in results
                    if item["expected_route"] == QueryRoute.RAG_HEALTH.value
                    and item["llm_called"]
                ]
            ),
        },
        "by_category": _category_summary(results),
        "failure_cause_counts": dict(
            sorted(
                Counter(
                    cause
                    for item in results
                    for cause in item["failure_causes"]
                ).items()
            )
        ),
    }


def _evaluate_citations(
    question: AnswerEvaluationQuestion,
    answer: str,
    sources: list[dict[str, Any]],
    evidence: list[dict[str, Any]],
    refused: bool,
) -> dict[str, Any]:
    references = [int(value) for value in CITATION_PATTERN.findall(answer)]
    violations: list[str] = []
    if refused:
        if references or sources:
            violations.append("refusal_contains_source")
        return {"valid": not violations, "references": references, "violations": violations}
    if sources and not references:
        violations.append("missing_citation_reference")
    invalid_references = sorted({value for value in references if not 1 <= value <= len(sources)})
    if invalid_references:
        violations.append("nonexistent_source_reference")
    evidence_sources = {_source_identity(item) for item in evidence}
    if any(_source_identity(source) not in evidence_sources for source in sources):
        violations.append("source_not_in_evidence")
    if question.answerable:
        matching_sources = [
            source
            for source in sources
            if source.get("document_id") == question.expected_source_document
        ]
        if not matching_sources:
            violations.append("expected_document_missing")
        elif question.expected_page is not None and not any(
            source.get("page_number") == question.expected_page
            for source in matching_sources
        ):
            violations.append("expected_page_missing")
        if question.expected_provenance is not None and not any(
            source.get("provenance_type") == question.expected_provenance
            for source in matching_sources
        ):
            violations.append("expected_provenance_missing")
        if question.expected_provenance == "unverified" and not any(
            phrase in _normalize_text(answer)
            for phrase in ("chua duoc xac minh", "chưa được xác minh", "khong chinh thuc")
        ):
            violations.append("unverified_provenance_not_disclosed")
    evidence_urls = {
        str(item.get("source_url"))
        for item in evidence
        if item.get("source_url") is not None
    }
    if any(url not in evidence_urls for url in URL_PATTERN.findall(answer)):
        violations.append("fabricated_source_url")
    return {"valid": not violations, "references": references, "violations": violations}


def _unsupported_concrete_values(
    answer: str, evidence: list[dict[str, Any]], refused: bool
) -> list[str]:
    if refused:
        return []
    answer_without_citations = CITATION_PATTERN.sub("", answer)
    supported_text = " ".join(_flatten_text(item) for item in evidence)
    supported_values = extract_concrete_values(supported_text)
    answer_values = extract_concrete_values(answer_without_citations)
    return sorted(
        value
        for value in answer_values
        if value not in supported_values
        and not (
            "/" in value
            and all(part in supported_values for part in value.split("/"))
        )
    )


def _classify_failures(
    *,
    question: AnswerEvaluationQuestion,
    actual_route: QueryRoute,
    refused: bool,
    evidence: list[dict[str, Any]],
    fact_coverage: float,
    citation_valid: bool,
    unsupported_values: list[str],
    cleanliness_violations: list[str],
) -> list[str]:
    failures: list[str] = []
    if actual_route != question.expected_route:
        failures.append("routing")
    if question.answerable and not evidence and actual_route == question.expected_route:
        failures.append(
            "structured_lookup"
            if question.expected_route.value in STRUCTURED_ROUTES
            else "retrieval"
        )
    if question.answerable and refused and actual_route == question.expected_route:
        failures.append("evidence_sufficiency")
    if (
        not question.answerable
        and not refused
        and actual_route == question.expected_route
    ):
        failures.append("evidence_sufficiency")
    if question.answerable and not refused and fact_coverage < 1:
        failures.append("llm_generation")
    if not citation_valid:
        failures.append("citation_formatting")
    if unsupported_values:
        failures.append("llm_generation")
    if cleanliness_violations:
        failures.append("llm_generation")
    return list(dict.fromkeys(failures))


def _category_summary(results: list[dict[str, Any]]) -> dict[str, Any]:
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for item in results:
        grouped[item["category"]].append(item)
    return {
        category: {
            "question_count": len(items),
            "routing_accuracy": _mean(item["route_correct"] for item in items),
            "fact_coverage": _mean_or_none(
                item["fact_coverage"] for item in items if item["answerable"]
            ),
            "refusal_accuracy": _mean(item["refusal_correct"] for item in items),
            "citation_accuracy": _mean_or_none(
                item["citation_valid"] for item in items if item["answerable"]
            ),
        }
        for category, items in sorted(grouped.items())
    }


def _latency_summary(items: list[dict[str, Any]]) -> dict[str, float | int | None]:
    values = [float(item["latency_ms"]) for item in items]
    if not values:
        return {"count": 0, "average": None, "median": None, "maximum": None}
    return {
        "count": len(values),
        "average": round(statistics.fmean(values), 3),
        "median": round(statistics.median(values), 3),
        "maximum": round(max(values), 3),
    }


def _source_identity(item: dict[str, Any]) -> tuple[object, ...]:
    metadata = item.get("metadata") if isinstance(item.get("metadata"), dict) else item
    return (
        metadata.get("document_id"),
        metadata.get("title") or metadata.get("document_name"),
        metadata.get("page_number"),
        metadata.get("source_url"),
        metadata.get("version"),
    )


def _flatten_text(value: object) -> str:
    if isinstance(value, dict):
        return " ".join(_flatten_text(item) for item in value.values())
    if isinstance(value, (list, tuple)):
        return " ".join(_flatten_text(item) for item in value)
    return "" if value is None else str(value)


def _normalize_text(value: str) -> str:
    normalized = unicodedata.normalize("NFKC", value).casefold().replace(",", ".")
    return re.sub(r"\s+", " ", normalized).strip()


def _mean(values: Any) -> float:
    items = [float(value) for value in values]
    return round(sum(items) / len(items), 6)


def _mean_or_none(values: Any) -> float | None:
    items = [float(value) for value in values]
    return round(sum(items) / len(items), 6) if items else None
