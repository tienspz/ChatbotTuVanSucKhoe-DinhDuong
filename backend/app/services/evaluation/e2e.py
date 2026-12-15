"""Public HTTP answer checks against a local source-page oracle, not an LLM judge."""

import csv
import json
import math
import re
import statistics
from collections import Counter
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from app.schemas.chat import ChatResponse
from app.services.advisor.answer_repair import extract_canonical_answer
from app.services.advisor.retrieval_query import build_retrieval_query
from app.services.advisor.validation import UNSAFE_RESPONSE_MARKERS
from app.services.advisor.models import EvidenceItem, EvidenceType
from app.services.document.loaders import load_document
from app.services.document.manifest import LoadedDatasetManifest, trusted_metadata_from_manifest
from app.services.evaluation.answers import AnswerEvaluationQuestion, evaluate_answer_case
from app.services.structured.source import source_metadata_from_manifest


_CITATION_MARKER = re.compile(r"\s*\[Nguồn\s+\d+\]", re.IGNORECASE)


def build_source_oracle(manifest: LoadedDatasetManifest) -> list[dict[str, Any]]:
    """Read original local pages/CSV, never call retrieval or generation.

    Page-level concrete-value support is weaker than selected-chunk grounding.
    API intentionally does not expose raw evidence; do not pretend this is it.
    """
    oracle = []
    for entry in manifest.manifest.documents:
        path = manifest.resolve_document_path(entry)
        if path.suffix.lower() == ".csv":
            with path.open(encoding="utf-8-sig", newline="") as stream:
                rows = list(csv.DictReader(stream))
            metadata = source_metadata_from_manifest(entry).model_dump(mode="json")
            oracle.append({**metadata, "page_number": None, "content": str(rows)})
        else:
            document = load_document(path, trusted_metadata=trusted_metadata_from_manifest(entry))
            for section in document.sections:
                oracle.append({**section.metadata.model_dump(mode="json"), "content": section.text})
    return oracle


def build_pdf_corpus_oracle(chunks_path: Path) -> list[dict[str, Any]]:
    """Build a citation oracle from the active ``chunks.jsonl`` corpus.

    The oracle mirrors the metadata the API may return for each PDF chunk so
    citation checks stay independent from the live retriever.
    """
    oracle: list[dict[str, Any]] = []
    for line in chunks_path.read_text(encoding="utf-8-sig").splitlines():
        if not line.strip():
            continue
        chunk = json.loads(line)
        page_start = int(chunk.get("page_start") or 1)
        oracle.append(
            {
                "document_id": chunk.get("doc_id"),
                "title": chunk.get("title"),
                "page_number": page_start,
                "page_end": int(chunk.get("page_end") or page_start),
                "source_url": chunk.get("source_url"),
                "provenance_type": chunk.get("provenance_type") or "official_document",
                "publisher": chunk.get("author") or chunk.get("publisher"),
                "issuer": chunk.get("issuer")
                or chunk.get("author")
                or chunk.get("publisher"),
                "year": chunk.get("year") or None,
                "audience": chunk.get("audience"),
                "region": chunk.get("region"),
                "version": chunk.get("version") or None,
                "effective_date": chunk.get("effective_date") or None,
                "content": chunk.get("text") or "",
            }
        )
    return oracle


def evaluate_http_answer(
    question: AnswerEvaluationQuestion,
    response: ChatResponse,
    oracle: list[dict[str, Any]],
    *,
    latency_ms: float,
    required_provider: str,
    refusal_messages: Sequence[str] = (),
) -> dict[str, Any]:
    sources = [source.model_dump(mode="json") for source in response.sources]
    cited_pages = [item for item in oracle if any(
        item["document_id"] == source["document_id"]
        and item.get("page_number") == source["page_number"] for source in sources
    )]
    judged = evaluate_answer_case(
        question, actual_route=response.route, answer=response.answer,
        sources=sources, evidence=cited_pages, latency_ms=latency_ms,
        llm_called=response.generation_called,
        refusal_messages=refusal_messages,
    )
    metadata_errors = []
    for source in sources:
        candidates = [item for item in cited_pages if item["document_id"] == source["document_id"]
                      and item.get("page_number") == source["page_number"]]
        if not any(all(source[field] == item.get(field) for field in source) for item in candidates):
            metadata_errors.append("public_source_metadata_not_in_local_oracle")
    judged["citation_violations"].extend(sorted(set(metadata_errors)))
    judged["citation_contract_valid"] = (
        judged["citation_contract_valid"] and not metadata_errors
    )
    judged["citation_valid"] = judged["citation_valid"] and not metadata_errors
    # Production cleanliness markers are stricter than the historical evaluator.
    unsafe = [marker for marker in UNSAFE_RESPONSE_MARKERS if marker in response.answer.casefold()]
    judged["cleanliness_violations"] = sorted(set(judged["cleanliness_violations"] + unsafe))
    extractive_answer = _is_source_backed_extractive_answer(
        question, response, cited_pages
    )
    provider_matches = response.provider == required_provider
    judged["provider_correct"] = (
        provider_matches or extractive_answer
        if question.answerable and question.expected_route.value == "RAG_HEALTH"
        else response.provider is None
    )
    judged["provider_resolution"] = (
        "provider"
        if provider_matches
        else "canonical_extractive"
        if extractive_answer
        else "missing_or_mismatched"
    )
    judged["overall_pass"] = all((
        judged["route_correct"], judged["fact_coverage"] == 1.0,
        judged["refusal_correct"], judged["citation_valid"], judged["provider_correct"],
        not judged["hallucinated"], not judged["cleanliness_violations"],
        not judged.get("refusal_with_source", False),
    ))
    judged["concrete_value_check_scope"] = "cited_local_pages_or_structured_csv_not_selected_chunks"
    return judged


def _is_source_backed_extractive_answer(
    question: AnswerEvaluationQuestion,
    response: ChatResponse,
    cited_pages: Sequence[dict[str, Any]],
) -> bool:
    if (
        question.expected_route.value != "RAG_HEALTH"
        or response.route.value != "RAG_HEALTH"
        or response.provider is not None
        or response.model is not None
    ):
        return False
    evidence = tuple(
        EvidenceItem(
            content=str(item["content"]),
            evidence_type=EvidenceType.RAG_CHUNK,
            document_id=item.get("document_id"),
            title=item.get("title"),
            page_number=item.get("page_number"),
        )
        for item in cited_pages
        if item.get("content")
    )
    # The service extracts the canonical answer from the rewritten query, so a
    # follow-up that names its topic only in the history must be checked against
    # that same query.
    rewritten = build_retrieval_query(question.question, question.history).query
    answer_prefix = re.sub(
        r"\s+", " ", _CITATION_MARKER.sub("", response.answer)
    ).strip()
    for query in (question.question, rewritten):
        canonical = extract_canonical_answer(query, evidence)
        if canonical is None:
            continue
        expected_prefix = re.sub(
            r"\s+", " ", _CITATION_MARKER.sub("", canonical)
        ).strip()
        if answer_prefix.startswith(expected_prefix):
            return True
    return False


def latency_summary(values: list[float]) -> dict[str, float | int | None]:
    if not values:
        return dict(count=0, average=None, median=None, p95=None, maximum=None)
    ordered = sorted(values)
    return {
        "count": len(values), "average": round(statistics.fmean(values), 3),
        "median": round(statistics.median(values), 3),
        "p95": round(ordered[math.ceil(.95 * len(values)) - 1], 3),
        "maximum": round(max(values), 3),
    }


def calculate_e2e_metrics(results: list[dict[str, Any]]) -> dict[str, Any]:
    """Use all submitted cases as denominator; errors are never treated as refusals."""
    if not results:
        raise ValueError("At least one submitted case is required")
    def rate(items: list[dict[str, Any]], key: str) -> float | None:
        return round(sum(float(item.get(key, 0)) for item in items) / len(items), 6) if items else None
    structured = [r for r in results if r["answerable"] and r["expected_route"].startswith("STRUCTURED_")]
    rag = [r for r in results if r["answerable"] and r["expected_route"] == "RAG_HEALTH"]
    unsupported = [r for r in results if not r["answerable"]]
    completed = [r for r in results if r["http_completed"]]
    answered = [r for r in completed if not r.get("refused")]
    accepted_unsupported = [r for r in unsupported if r["http_completed"] and not r.get("refused")]
    return {
        "total_questions": len(results), "http_completion_rate": rate(results, "http_completed"),
        "routing_accuracy": rate(results, "route_correct"),
        "expected_route_distribution": dict(Counter(r["expected_route"] for r in results)),
        "structured_answerable_count": len(structured), "structured_fact_accuracy": rate(structured, "fact_coverage"),
        "rag_answerable_count": len(rag), "rag_required_fact_coverage": rate(rag, "fact_coverage"),
        "citation_validity": rate(results, "citation_valid"),
        "citation_validity_on_answered": rate(answered, "citation_valid"),
        # Three citation sub-metrics so a failure names its own cause.
        "citation_has_reference_rate": rate(answered, "citation_has_reference"),
        "citation_document_match_rate": rate(
            [item for item in answered if item["answerable"]], "citation_document_match"
        ),
        "citation_page_match_rate": rate(
            [item for item in answered if item.get("citation_page_match") is not None],
            "citation_page_match",
        ),
        "citation_contract_valid_rate": rate(answered, "citation_contract_valid"),
        "refusal_with_source_count": sum(
            bool(item.get("refusal_with_source")) for item in results
        ),
        "refusal_accuracy": rate(results, "refusal_correct"),
        # How each abstention was recognised: fixed text or the model's own wording.
        "refusal_kind_counts": dict(
            sorted(Counter(str(item["refusal_kind"]) for item in results if item.get("refusal_kind")).items())
        ),
        "false_refusals": sum(r["answerable"] and r.get("refused", False) for r in completed),
        "unsupported_answer_acceptance": len(accepted_unsupported),
        "unsupported_answer_rate": round(len(accepted_unsupported) / len(unsupported), 6) if unsupported else None,
        "provider_failures": sum(r.get("error_category") == "provider" for r in results),
        "dependency_failures_unattributed": sum(r.get("error_category") == "provider_or_retrieval" for r in results),
        "http_error_count": sum(r["http_status"] is not None and r["http_status"] >= 400 for r in results),
        "transport_or_contract_error_count": sum(r.get("error_category") in {"transport", "contract"} for r in results),
        "detected_unsupported_values": sum(bool(r.get("unsupported_concrete_values")) for r in results),
        "detected_leakage": sum(bool(r.get("cleanliness_violations")) for r in results),
        "passed_cases": sum(r["overall_pass"] for r in results),
        "latency_ms": {
            "overall": latency_summary([r["latency_ms"] for r in results]),
            "by_expected_route": {route: latency_summary([r["latency_ms"] for r in results if r["expected_route"] == route])
                                  for route in ("STRUCTURED_NUTRITION", "STRUCTURED_BMI", "RAG_HEALTH", "UNKNOWN")},
        },
        "latency_definition": "client wall-clock incl. HTTP, init and queue; nearest-rank p95",
    }
