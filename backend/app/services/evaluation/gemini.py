"""Safe retry aggregates and literal citation diagnostics for offline evaluation."""

import re
import statistics
from collections import Counter
from typing import Any

from app.services.advisor.evidence import citations_from_evidence
from app.services.advisor.errors import CitationValidationError, MalformedAdvisorResponseError
from app.services.advisor.models import EvidenceItem
from app.services.advisor.validation import (
    CITATION_PATTERN,
    ensure_response_clean,
    unsupported_cited_values,
    validate_rag_answer,
)


def latency_summary(values: list[float]) -> dict[str, float] | None:
    if not values:
        return None
    ordered = sorted(values)
    position = (len(ordered) - 1) * 0.95
    lower = int(position)
    upper = min(lower + 1, len(ordered) - 1)
    return {
        "average": round(statistics.fmean(values), 3),
        "median": round(statistics.median(values), 3),
        "p95": round(ordered[lower] + (ordered[upper] - ordered[lower]) * (position - lower), 3),
        "maximum": round(max(values), 3),
    }


def summarize_provider_metrics(records: list[dict[str, Any]]) -> dict[str, Any]:
    failed_attempts = [a for row in records for a in row["attempts"] if not a["success"]]
    retries = sum(row["required_retry"] for row in records)
    return {
        "generation_request_count": len(records),
        "total_provider_calls": sum(row["provider_calls"] for row in records),
        "initial_successful_calls": sum(row["initial_success"] for row in records),
        "calls_requiring_retry": retries,
        "retries_attempted": sum(row["retries_attempted"] for row in records),
        "retry_success_count": sum(row["retry_success"] for row in records),
        "retry_success_rate": sum(row["retry_success"] for row in records) / retries if retries else None,
        "retry_exhaustion_count": sum(row["retry_exhausted"] for row in records),
        "provider_error_attempt_count": len(failed_attempts),
        "terminal_provider_error_count": sum(not row["provider_success"] for row in records),
        "terminal_provider_error_rate": sum(not row["provider_success"] for row in records) / len(records) if records else None,
        "provider_error_categories": dict(Counter(a["category"] for a in failed_attempts)),
        "http_status_counts": dict(Counter(str(a["http_status"]) for a in failed_attempts if a["http_status"] is not None)),
        "retry_after_seconds_observed": [a["retry_after_seconds"] for a in failed_attempts if a["retry_after_seconds"] is not None],
        "quota_indication_count": sum(a["quota_indicated"] for a in failed_attempts),
        "daily_limit_indication_count": sum(a["daily_limit_indicated"] for a in failed_attempts),
        "latency_ms": {
            "successful_first_attempt": latency_summary([row["latency_including_retry_ms"] for row in records if row["initial_success"]]),
            "requiring_retry": latency_summary([row["latency_including_retry_ms"] for row in records if row["required_retry"]]),
            "overall_including_backoff": latency_summary([row["latency_including_retry_ms"] for row in records]),
        },
    }


def citation_diagnostic(answer: str, evidence: tuple[EvidenceItem, ...]) -> dict[str, Any]:
    refs = [int(value) for value in CITATION_PATTERN.findall(answer)]
    sources = citations_from_evidence(evidence)
    category = None
    try:
        validate_rag_answer(answer, evidence)
    except CitationValidationError:
        category = (
            "B_malformed_marker" if not refs and re.search(r"nguồn", answer, re.IGNORECASE)
            else "A_no_marker" if not refs
            else "C_out_of_range" if any(ref < 1 or ref > len(sources) for ref in refs)
            else "H_source_value_mismatch" if unsupported_cited_values(answer, evidence)
            else "G_missing_source_identity"
        )
    except MalformedAdvisorResponseError:
        category = "non_citation_validation_failure"
    try:
        ensure_response_clean(answer)
        safe_final = answer
    except MalformedAdvisorResponseError:
        safe_final = None
    return {
        "citation_category": category,
        "exact_citation_markers": CITATION_PATTERN.findall(answer),
        "source_count": len(sources),
        "raw_final_answer": safe_final,
        "raw_final_redacted_for_cleanliness": safe_final is None,
        "note": "Final text only, not reasoning or provider internals; no citations repaired. Numeric values are checked against the sources cited in their sentence; semantic entailment is not automatically verified.",
    }
