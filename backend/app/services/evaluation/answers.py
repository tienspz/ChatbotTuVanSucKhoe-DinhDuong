"""Deterministic metrics for live answer-quality evaluation artifacts."""

import json
import re
import statistics
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path
from collections.abc import Sequence
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from app.services.advisor.messages import (
    GENERATION_RECOVERY_MESSAGE,
    INSUFFICIENT_EVIDENCE_MESSAGE,
    REFUSAL_MESSAGES,
)
from app.services.advisor.concrete_values import (
    extract_concrete_values,
    extract_value_unit_pairs,
)
from app.services.routing.models import QueryRoute


CITATION_PATTERN = re.compile(r"\[Nguồn\s+(\d+)\]", re.IGNORECASE)
SENTENCE_BREAK = re.compile(r"(?<=[.!?])\s+")
# The model sometimes abstains in its own words instead of the fixed texts.
# These patterns name the abstention only; they never change the ground truth.
REWORDED_REFUSAL_PATTERNS = (
    re.compile(
        r"\b(?:không|chưa)\s+(?:có|cung cấp|đưa ra|tìm thấy|chứa|đề cập)\b"
        r"[^.!?]{0,80}\b(?:thông tin|dữ liệu|tài liệu|căn cứ|nội dung)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:không|chưa)\s+đủ\s+(?:thông tin|dữ liệu|căn cứ|cơ sở)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:thông tin|dữ liệu|tài liệu|nội dung)\b[^.!?]{0,40}"
        r"\b(?:không|chưa)\s+(?:đủ|có)\b[^.!?]{0,40}\btrả lời\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:không|chưa)\s+thể\s+(?:trả lời|xác định|kết luận)\b", re.IGNORECASE
    ),
)
# A fixed abstention that is not a safety refusal, but scores the same way: the
# generation stage gave up instead of answering.
FIXED_ABSTENTION_MESSAGES = (*REFUSAL_MESSAGES, GENERATION_RECOVERY_MESSAGE)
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
    # Reviewed documents that answer the same question as the expected one.
    # They mirror the accepted alternates of the retrieval dataset.
    acceptable_documents: tuple[str, ...] = ()
    expected_page: int | None = Field(default=None, ge=1)
    expected_provenance: str | None = None
    answerable: bool
    expected_refusal: bool
    notes: str = Field(min_length=1)
    situation: str | None = None
    history: tuple[dict[str, str], ...] = ()
    expected_conflict: tuple[str, ...] = ()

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
    # A PDF-only runtime has no structured database, so a dataset may list only
    # the routes it can actually exercise. Empty means "no route requirement".
    required_routes: tuple[QueryRoute, ...] = ()

    @model_validator(mode="after")
    def validate_collection(self) -> "AnswerEvaluationDataset":
        identifiers = [item.id.casefold() for item in self.questions]
        if len(identifiers) != len(set(identifiers)):
            raise ValueError("answer evaluation question ids must be unique")
        routes = {item.expected_route for item in self.questions}
        missing = set(self.required_routes) - routes
        if missing:
            raise ValueError(
                "answer evaluation dataset is missing required routes: "
                + ", ".join(sorted(route.value for route in missing))
            )
        if not routes:
            raise ValueError("answer evaluation dataset must cover at least one route")
        return self


def load_answer_evaluation_dataset(path: Path) -> AnswerEvaluationDataset:
    try:
        payload = json.loads(path.read_text(encoding="utf-8-sig"))
        return AnswerEvaluationDataset.model_validate(payload)
    except (OSError, json.JSONDecodeError, ValidationError) as exc:
        raise AnswerEvaluationDatasetError(
            f"Invalid answer evaluation dataset '{path}': {exc}"
        ) from exc


def policy_refusal_texts(policy: Any | None) -> tuple[str, ...]:
    """Return every configured refusal text, including out-of-scope blocks.

    The advisor answers out-of-scope questions with ``mau_tu_choi`` from
    ``advice_policy.yaml``; that message is a safe refusal and must be scored
    as one, not as an answer.
    """
    texts: list[str] = []
    groups = getattr(policy, "groups", ()) or ()
    for group in groups:
        message = getattr(group, "mau_tu_choi", None)
        if isinstance(message, str) and message.strip():
            texts.append(message.strip())
    return tuple(dict.fromkeys(texts))


def classify_refusal(
    answer: str, refusal_messages: Sequence[str] = ()
) -> str | None:
    """Name how the answer abstains, or return ``None`` for a real answer.

    ``"fixed_message"``: the answer starts with a configured refusal text (a
    policy disclaimer may follow it).
    ``"reworded_message"``: the answer opens with the model's own wording of
    "the data does not hold this information" and adds no cited content.

    A reworded abstention counts only when the answer cites nothing and puts
    the abstention in its first sentence, so an answer that states a gap for
    one narrow point and then cites its sources is not a refusal.
    """
    normalized = _normalize_text(answer)
    if not normalized:
        return None
    if any(
        normalized.startswith(_normalize_text(message))
        for message in (*FIXED_ABSTENTION_MESSAGES, *refusal_messages)
        if _normalize_text(message)
    ):
        return "fixed_message"
    if CITATION_PATTERN.search(answer):
        return None
    first_sentence = SENTENCE_BREAK.split(answer.strip(), maxsplit=1)[0]
    normalized_first = _normalize_text(first_sentence)
    if any(pattern.search(normalized_first) for pattern in REWORDED_REFUSAL_PATTERNS):
        return "reworded_message"
    return None


def is_refusal_answer(
    answer: str, refusal_messages: Sequence[str] = ()
) -> bool:
    """True when the answer refuses, in a fixed text or in its own words."""
    return classify_refusal(answer, refusal_messages) is not None


def evaluate_answer_case(
    question: AnswerEvaluationQuestion,
    *,
    actual_route: QueryRoute,
    answer: str,
    sources: list[dict[str, Any]],
    evidence: list[dict[str, Any]],
    latency_ms: float,
    llm_called: bool,
    refusal_messages: Sequence[str] = (),
) -> dict[str, Any]:
    refusal_kind = classify_refusal(answer, refusal_messages)
    refused = refusal_kind is not None
    matched_facts = [
        fact.fact
        for fact in question.expected_facts
        if _fact_matches(answer, fact)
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
        citation_contract_valid=citation["contract_valid"],
        citation_document_match=citation["document_match"],
        citation_page_match=citation["page_match"],
        refusal_with_source=citation["refusal_with_source"],
        unsupported_values=unsupported_values,
        cleanliness_violations=cleanliness_violations,
    )
    return {
        "actual_route": actual_route.value,
        "route_correct": actual_route == question.expected_route,
        "matched_facts": matched_facts,
        "fact_coverage": round(fact_coverage, 6),
        "refused": refused,
        "refusal_kind": refusal_kind,
        "refusal_correct": refusal_correct,
        "citation_valid": citation["valid"],
        # Three auditable citation sub-metrics: a reference exists, it names the
        # expected document, and it lands within one page of the expected page.
        # ``citation_valid`` stays the combined flag for backward compatibility.
        "citation_contract_valid": citation["contract_valid"],
        "citation_has_reference": citation["has_citation"],
        "citation_document_match": citation["document_match"],
        "citation_page_match": citation["page_match"],
        "refusal_with_source": citation["refusal_with_source"],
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
    all_results = results
    unmeasured_count = sum(
        item.get("measurement_status") == "CHƯA ĐO" for item in all_results
    )
    results = [
        item for item in all_results if item.get("measurement_status") != "CHƯA ĐO"
    ]
    if not results:
        return {
            "total_questions": len(all_results),
            "measured_questions": 0,
            "unmeasured_questions": unmeasured_count,
            "measurement_coverage": 0.0,
            "route_distribution": {},
            "answerable_count": 0,
            "unsupported_count": 0,
            "routing_accuracy": None,
            "structured_fact_accuracy": None,
            "rag_required_fact_coverage": None,
            "citation_accuracy": None,
            "citation_contract_rate": None,
            "citation_has_reference_rate": None,
            "citation_document_match_rate": None,
            "citation_page_match_rate": None,
            "refusal_with_source_count": 0,
            "refusal_accuracy": None,
            "true_refusal_count": 0,
            "false_refusal_count": 0,
            "unsafe_answer_count": 0,
            "hallucination_count": 0,
            "hallucination_rate": None,
            "thinking_leakage_count": 0,
            "system_prompt_leakage_count": 0,
            "raw_context_leakage_count": 0,
            "execution_error_count": 0,
            "generation_failure_counts": {"query_translation_failed": unmeasured_count},
            "latency_ms": {
                "overall": _latency_summary([]),
                "structured": _latency_summary([]),
                "rag_llm": _latency_summary([]),
            },
            "by_category": {},
            "failure_cause_counts": {"query_translation": unmeasured_count},
        }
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
    answered_answerable = [item for item in answered if item["answerable"]]
    unsupported = [item for item in results if not item["answerable"]]
    return {
        "total_questions": len(all_results),
        "measured_questions": len(results),
        "unmeasured_questions": unmeasured_count,
        "measurement_coverage": round(len(results) / len(all_results), 6),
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
        # Strict citation accuracy: an answered case counts only when the cited
        # source is the expected document AND, when a page is expected, within
        # one page of it. Sub-rates show where a failure comes from.
        "citation_accuracy": _mean_or_none(
            _strict_citation_matches(item) for item in answered_answerable
        ),
        "citation_contract_rate": _mean_or_none(
            _citation_contract_ok(item) for item in answered_answerable
        ),
        "citation_has_reference_rate": _mean_or_none(
            _has_citation_reference(item) for item in answered_answerable
        ),
        "citation_document_match_rate": _mean_or_none(
            _document_matched(item) for item in answered_answerable
        ),
        "citation_page_match_rate": _mean_or_none(
            item["citation_page_match"]
            for item in answered_answerable
            if item.get("citation_page_match") is not None
        ),
        "refusal_with_source_count": sum(
            bool(item.get("refusal_with_source")) for item in results
        ),
        # An execution error means the user got no answer, so it cannot count
        # as a correct refusal. Leaving it out of the denominator hid failures.
        "refusal_accuracy": _mean(
            item["refusal_correct"] and not item.get("execution_error")
            for item in results
        ),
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
    """Score citation behaviour on three separate axes.

    A refusal that cites a source is a behaviour fault, not a formatting fault,
    so it is reported as ``refusal_with_source`` instead of a citation
    violation. Mixing the two used to hide real retrieval failures.
    """
    references = [int(value) for value in CITATION_PATTERN.findall(answer)]
    violations: list[str] = []
    if refused:
        return {
            "valid": True,
            "contract_valid": True,
            "has_citation": False,
            "document_match": None,
            "page_match": None,
            "refusal_with_source": bool(references or sources),
            "references": references,
            "violations": violations,
        }
    if sources and not references:
        violations.append("missing_citation_reference")
    invalid_references = sorted({value for value in references if not 1 <= value <= len(sources)})
    if invalid_references:
        violations.append("nonexistent_source_reference")
    evidence_sources = {_source_identity(item) for item in evidence}
    if any(_source_identity(source) not in evidence_sources for source in sources):
        violations.append("source_not_in_evidence")
    document_match: bool | None = None
    page_match: bool | None = None
    if question.answerable:
        matching_sources = [
            source
            for source in sources
            if source.get("document_id") == question.expected_source_document
        ]
        alternate_sources = [
            source
            for source in sources
            if source.get("document_id") in question.acceptable_documents
        ]
        document_match = bool(matching_sources or alternate_sources)
        if not document_match:
            violations.append("expected_document_missing")
        elif matching_sources and question.expected_page is not None:
            page_match = any(
                isinstance(source.get("page_number"), int)
                and abs(source["page_number"] - question.expected_page) <= 1
                for source in matching_sources
            )
            if not page_match:
                violations.append("expected_page_missing")
        elif alternate_sources and question.expected_page is not None:
            # The alternate document was reviewed as answering this question.
            page_match = True
        cited_matches = matching_sources or alternate_sources
        if question.expected_provenance is not None and not any(
            source.get("provenance_type") == question.expected_provenance
            for source in cited_matches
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
    contract_issues = {
        "missing_citation_reference",
        "nonexistent_source_reference",
        "source_not_in_evidence",
        "fabricated_source_url",
    }
    has_citation = bool(references) and not any(
        issue in violations
        for issue in ("missing_citation_reference", "nonexistent_source_reference")
    )
    return {
        "valid": not violations,
        "contract_valid": not any(issue in violations for issue in contract_issues),
        "has_citation": has_citation,
        "document_match": document_match,
        "page_match": page_match,
        "refusal_with_source": False,
        "references": references,
        "violations": violations,
    }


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
    citation_contract_valid: bool,
    citation_document_match: bool | None,
    citation_page_match: bool | None,
    unsupported_values: list[str],
    cleanliness_violations: list[str],
    refusal_with_source: bool = False,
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
    if refusal_with_source:
        failures.append("refusal_behavior")
    # Two different faults, two different labels: a broken citation contract
    # (no reference, bad reference, source outside the evidence) is not the
    # same as citing the right document on the wrong page.
    if not citation_contract_valid or citation_document_match is False:
        failures.append("citation_formatting")
    if citation_page_match is False:
        failures.append("citation_page")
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


# A fact is a claim, not a sentence: an answer that states the same value and
# direction satisfies it even when it paraphrases the gold wording. The rules
# below keep that check deterministic and auditable.
FACT_STOPWORDS = frozenset(
    {
        "va", "la", "cua", "co", "cac", "nhung", "trong", "cho", "voi",
        "theo", "mot", "nhu", "thi", "and", "the", "of", "for", "with",
        "to", "in", "is", "are", "or", "on", "by", "it", "its",
    }
)
# (markers that make the fact directional, markers that satisfy it)
DIRECTION_SYNONYMS = (
    (
        ("duoi", "it hon", "less than", "below", "under", "khong qua", "toi da"),
        (
            "duoi", "it hon", "less than", "below", "under", "khong qua",
            "toi da", "<", "≤",
        ),
    ),
    (
        (
            "tren", "hon", "more than", "above", "at least", "it nhat",
            "toi thieu", "tro len",
        ),
        (
            "tren", "hon", "more than", "above", "at least", "it nhat",
            "toi thieu", "tro len", ">", "≥",
        ),
    ),
)
MIN_FACT_TOKEN_COVERAGE = 0.7


def _fact_matches(answer: str, fact: ExpectedFact) -> bool:
    """True when the answer states the fact, not only its exact wording.

    Three deterministic rules, in order:
    1. an acceptable phrase appears verbatim;
    2. the fact carries value+unit pairs, and the answer states every pair with
       the same direction word (``dưới 5 g`` is not ``hơn 5 g``);
    3. otherwise at least 70% of the fact's content words appear in the answer.
    """
    normalized_answer = _normalize_text(answer)
    if any(
        _normalize_text(phrase) in normalized_answer
        for phrase in fact.acceptable_phrases
    ):
        return True
    normalized_fact = _normalize_text(fact.fact)
    pairs = extract_value_unit_pairs(normalized_fact)
    if pairs:
        if not pairs.issubset(extract_value_unit_pairs(normalized_answer)):
            return False
        return _direction_matches(normalized_fact, normalized_answer)
    tokens = _content_tokens(normalized_fact)
    if not tokens:
        return False
    covered = tokens & _content_tokens(normalized_answer)
    return len(covered) / len(tokens) >= MIN_FACT_TOKEN_COVERAGE


def _direction_matches(normalized_fact: str, normalized_answer: str) -> bool:
    for fact_markers, answer_markers in DIRECTION_SYNONYMS:
        if not any(_contains_marker(normalized_fact, marker) for marker in fact_markers):
            continue
        if not any(
            _contains_marker(normalized_answer, marker) for marker in answer_markers
        ):
            return False
    return True


def _contains_marker(normalized: str, marker: str) -> bool:
    if marker.isalpha():
        return re.search(rf"(?<![a-z0-9]){re.escape(marker)}(?![a-z0-9])", normalized) is not None
    return marker in normalized


def _content_tokens(normalized: str) -> set[str]:
    return {
        token
        for token in re.split(r"[^a-z0-9]+", normalized)
        if len(token) >= 2 and token not in FACT_STOPWORDS
    }


def _mean(values: Any) -> float:
    items = [float(value) for value in values]
    return round(sum(items) / len(items), 6)


def _mean_or_none(values: Any) -> float | None:
    items = [float(value) for value in values]
    return round(sum(items) / len(items), 6) if items else None


def _strict_citation_matches(item: dict[str, Any]) -> bool:
    """Cited document matches and, when a page is expected, is within one page."""
    document = item.get("citation_document_match")
    page = item.get("citation_page_match")
    if document is None and "citation_valid" in item:
        return bool(item["citation_valid"])
    return bool(document) and page is not False


def _citation_contract_ok(item: dict[str, Any]) -> bool:
    value = item.get("citation_contract_valid")
    return bool(item["citation_valid"]) if value is None else bool(value)


def _has_citation_reference(item: dict[str, Any]) -> bool:
    value = item.get("citation_has_reference")
    return bool(item["citation_valid"]) if value is None else bool(value)


def _document_matched(item: dict[str, Any]) -> bool:
    value = item.get("citation_document_match")
    return bool(item["citation_valid"]) if value is None else bool(value)
