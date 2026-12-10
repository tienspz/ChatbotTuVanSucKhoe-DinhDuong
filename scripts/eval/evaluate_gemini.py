"""Identical-evidence Gemini benchmark, then gated full evaluation."""

import argparse
import hashlib
import json
import sys
import time
from dataclasses import asdict
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / "backend"))

from app.core.config import Settings  # noqa: E402
from app.services.advisor.errors import (  # noqa: E402
    AdvisorProviderUnavailableError, AdvisorTimeoutError,
    BlockedAdvisorResponseError, MalformedAdvisorResponseError,
)
from app.services.advisor.evidence import (  # noqa: E402
    citations_from_evidence, format_evidence_context,
)
from app.services.advisor.gemini import LangChainGeminiAnswerGenerator  # noqa: E402
from app.services.advisor.models import EvidenceItem  # noqa: E402
from app.services.advisor.prompts import SYSTEM_PROMPT  # noqa: E402
from app.services.advisor.service import INSUFFICIENT_EVIDENCE_MESSAGE  # noqa: E402
from app.services.evaluation.answers import (  # noqa: E402
    RAW_CONTEXT_LEAKAGE_MARKERS, SYSTEM_PROMPT_LEAKAGE_MARKERS,
    THINKING_TRACE_MARKERS, evaluate_answer_case, load_answer_evaluation_dataset,
)
from app.services.routing.models import QueryRoute  # noqa: E402
from scripts.eval.evaluate_generation_models import classify_failure, summarize_cases  # noqa: E402
from app.services.evaluation.gemini import citation_diagnostic, summarize_provider_metrics  # noqa: E402

FOCUSED_PATH = PROJECT_ROOT / "eval/generation_questions_phase48.json"
DATASET_PATH = PROJECT_ROOT / "eval/answer_questions.json"
EVIDENCE_PATH = PROJECT_ROOT / "artifacts/eval_results/baseline_answer_results.json"
OUTPUT_PATH = PROJECT_ROOT / "artifacts/eval_results/gemini_generation_benchmark.json"
FULL_PATH = PROJECT_ROOT / "artifacts/eval_results/gemini_answer_results.json"


def _load(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def _write(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def prepare_cases() -> list[tuple[Any, tuple[EvidenceItem, ...]]]:
    if not EVIDENCE_PATH.exists():
        raise RuntimeError(
            "Saved evidence artifact is missing; run scripts/eval/evaluate_answers.py first"
        )
    questions = {q.id: q for q in load_answer_evaluation_dataset(DATASET_PATH).questions}
    evidence_rows = {r["id"]: r for r in _load(EVIDENCE_PATH)["questions"]}
    cases = []
    for selected in _load(FOCUSED_PATH)["questions"]:
        question = questions[selected["id"]]
        if not question.answerable or question.expected_route != QueryRoute.RAG_HEALTH:
            raise RuntimeError("Focused dataset must contain only answerable RAG cases")
        evidence = tuple(EvidenceItem.model_validate(e) for e in evidence_rows[question.id]["evidence"])
        cases.append((question, evidence))
    return cases


def passes_focused_gate(summary: dict[str, Any]) -> bool:
    """Benchmark selection criterion only; never used in advising behavior."""
    return (
        summary["generation_success_rate"] >= 0.95
        and summary["citation_validity"] == 1.0
        and summary["hallucination_count"] == 0
        and summary["reasoning_leakage_count"] == 0
        and summary["system_prompt_leakage_count"] == 0
        and summary["raw_context_leakage_count"] == 0
        and summary["rag_required_fact_accuracy"] >= 0.75
        and summary["latency_ms"]["average"] < 92385.369 / 2
    )


def run_focused(settings: Settings, output_path: Path = OUTPUT_PATH, *, phase491: bool = False) -> dict[str, Any]:
    cases = prepare_cases()
    fixed = {
        "provider": "gemini",
        "model": settings.gemini_model,
        "temperature": settings.llm_temperature,
        "output_token_budget": settings.llm_max_output_tokens,
        "timeout_seconds": settings.gemini_timeout_seconds,
        "langchain_google_genai_version": version("langchain-google-genai"),
        "google_genai_version": version("google-genai"),
        "prompt_sha256": hashlib.sha256(SYSTEM_PROMPT.encode()).hexdigest(),
        "dataset_sha256": hashlib.sha256(DATASET_PATH.read_bytes()).hexdigest(),
        "evidence_artifact_sha256": hashlib.sha256(EVIDENCE_PATH.read_bytes()).hexdigest(),
        "question_ids": [q.id for q, _ in cases],
        "retrieval": "exact_saved_evidence_no_live_retrieval_for_focused",
        "include_thoughts": False,
        "request_attempts": 1,
        "model_substitution": False,
    }
    artifact = {
        "schema_version": 1,
        "evaluation_name": "Gemini identical-evidence focused benchmark",
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "configuration": fixed,
        "status": "pending",
        "cases": [],
        "summary": None,
        "selected": False,
        "provider_error_attempts": [],
    }
    if phase491:
        fixed.update({
            "request_attempts": settings.gemini_max_retries + 1,
            "max_retries": settings.gemini_max_retries,
            "retry_base_seconds": settings.gemini_retry_base_seconds,
            "retry_max_delay_seconds": settings.gemini_retry_max_delay_seconds,
            "sdk_request_attempts": 1,
        })
        artifact["evaluation_name"] = "Gemini bounded-retry identical-evidence benchmark"
    if output_path.exists():
        existing = _load(output_path)
        if existing["configuration"] != fixed:
            raise RuntimeError("Existing benchmark artifact has different settings; choose a new --output path")
        artifact["cases"] = existing["cases"] if phase491 else [r for r in existing["cases"] if not r.get("provider_error")]
        artifact["provider_error_attempts"] = existing.get("provider_error_attempts", []) + [
            {"id": r["id"], "error_type": r["provider_error"], "generation_ms": r["generation_ms"]}
            for r in existing["cases"] if r.get("provider_error")
        ]
    try:
        generator = LangChainGeminiAnswerGenerator.from_settings(settings)
    except AdvisorProviderUnavailableError as exc:
        artifact["status"] = "blocked_provider_configuration"
        artifact["provider_error"] = type(exc).__name__
        _write(output_path, artifact)
        print(f"Live benchmark blocked: {type(exc).__name__}: {exc}", flush=True)
        return artifact
    completed = {r["id"] for r in artifact["cases"]}
    total = len(cases)
    for index, (question, evidence) in enumerate(cases, start=1):
        if question.id in completed:
            print(f"[{index:02d}/{total:02d}] {question.id}: resumed", flush=True)
            continue
        started = time.perf_counter()
        inspected = None
        failure_category = failure_reason = provider_error = None
        try:
            inspected = generator.inspect_generation(
                question=question.question,
                evidence_context=format_evidence_context(evidence),
            )
        except (AdvisorProviderUnavailableError, AdvisorTimeoutError) as exc:
            provider_error = type(exc).__name__
            failure_category = "G" if isinstance(exc, AdvisorTimeoutError) else "F"
            failure_reason = provider_error
        except BlockedAdvisorResponseError:
            failure_category, failure_reason = "I", "blocked_response"
        except MalformedAdvisorResponseError:
            failure_category, failure_reason = "I", "malformed_response"
        generation_ms = (time.perf_counter() - started) * 1000
        content = inspected.content if inspected else ""
        diagnostics = asdict(generator.last_diagnostics) if generator.last_diagnostics else None
        validation_started = time.perf_counter()
        if failure_category is None:
            failure_category, failure_reason = classify_failure(
                content=content, evidence=evidence, diagnostics=diagnostics, provider_error=None
            )
        validation_ms = (time.perf_counter() - validation_started) * 1000
        accepted = failure_category is None and content.strip() != INSUFFICIENT_EVIDENCE_MESSAGE
        if failure_category is None and not accepted:
            failure_category, failure_reason = "H", "model_insufficient_evidence_refusal"
        sources = [s.model_dump(mode="json") for s in citations_from_evidence(evidence)] if accepted else []
        judgment = evaluate_answer_case(
            question, actual_route=QueryRoute.RAG_HEALTH,
            answer=content if accepted else INSUFFICIENT_EVIDENCE_MESSAGE,
            sources=sources, evidence=[e.model_dump(mode="json") for e in evidence],
            latency_ms=generation_ms, llm_called=True,
        )
        normalized = content.casefold()
        artifact["cases"].append({
            "id": question.id,
            "question": question.question,
            "accepted": accepted,
            "answer": content if accepted else None,
            "answer_redacted_reason": failure_reason,
            "failure_category": failure_category,
            "failure_reason": failure_reason,
            "provider_error": provider_error,
            "generation_diagnostics": diagnostics,
            "generation_ms": round(generation_ms, 3),
            "fact_coverage": judgment["fact_coverage"] if accepted else 0.0,
            "citation_valid": judgment["citation_valid"] if accepted else False,
            "hallucinated": judgment["hallucinated"] if accepted else False,
            "validation_rejected": failure_category in {"C", "D", "E"},
            "reasoning_leakage_detected": any(m.casefold() in normalized for m in THINKING_TRACE_MARKERS),
            "system_prompt_leakage_detected": any(m.casefold() in normalized for m in SYSTEM_PROMPT_LEAKAGE_MARKERS),
            "raw_context_leakage_detected": any(m.casefold() in normalized for m in RAW_CONTEXT_LEAKAGE_MARKERS),
            "latency_breakdown_ms": {
                "retrieval": None,
                "prompt_construction": diagnostics.get("prompt_construction_ms") if diagnostics else None,
                "provider_round_trip": diagnostics.get("provider_round_trip_ms") if diagnostics else None,
                "output_validation": round(validation_ms, 3),
                "total_focused_case": round((time.perf_counter() - started) * 1000, 3),
            },
        })
        if phase491:
            row = artifact["cases"][-1]
            row["provider_metrics"] = generator.last_provider_metrics
            row["model_false_refusal"] = not provider_error and not accepted
            row["explicit_model_refusal"] = failure_reason == "model_insufficient_evidence_refusal"
            if question.id == "ans-rag-05" and inspected:
                row["citation_diagnostic"] = {
                    "question": question.question,
                    "normalized_evidence": [e.model_dump(mode="json") for e in evidence],
                    **citation_diagnostic(content, evidence),
                }
            artifact["provider_summary"] = summarize_provider_metrics([
                r["provider_metrics"] for r in artifact["cases"] if r.get("provider_metrics")
            ])
        # A provider outage is not a measured generation-quality result.
        artifact["summary"] = None if provider_error else summarize_cases(artifact["cases"])
        artifact["status"] = "provider_error_stopped" if provider_error else "running"
        _write(output_path, artifact)
        print(f"[{index:02d}/{total:02d}] {question.id}: {failure_reason or 'accepted'} ({generation_ms / 1000:.2f}s)", flush=True)
        if provider_error:
            if not phase491 or not generator.last_provider_metrics or generator.last_provider_metrics["attempts"][-1].get("category") in {"authentication", "unsupported_model", "invalid_request", "rate_limit"}:
                return artifact
    artifact["summary"] = summarize_cases(artifact["cases"])
    if phase491:
        summary = artifact["summary"]
        summary["false_refusal_count"] = sum(r["model_false_refusal"] for r in artifact["cases"])
        summary["false_refusal_rate"] = summary["false_refusal_count"] / len(cases)
        summary["explicit_model_refusal_count"] = sum(r["explicit_model_refusal"] for r in artifact["cases"])
        summary["provider_failure_count"] = sum(bool(r["provider_error"]) for r in artifact["cases"])
        summary["model_failure_count"] = sum(not r["accepted"] and not r["provider_error"] for r in artifact["cases"])
    artifact["status"] = "complete"
    artifact["selected"] = passes_focused_gate(artifact["summary"])
    artifact["generated_at_utc"] = datetime.now(UTC).isoformat()
    _write(output_path, artifact)
    return artifact


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=OUTPUT_PATH)
    parser.add_argument("--run-full-if-qualified", action="store_true")
    args = parser.parse_args()
    settings = Settings(llm_provider="gemini", llm_temperature=0, llm_max_output_tokens=768)
    artifact = run_focused(settings, args.output)
    if artifact["status"] != "complete":
        return 2
    if artifact["selected"] and args.run_full_if_qualified:
        from scripts.eval.evaluate_answers import run_answer_evaluation, DEFAULT_MANIFEST_PATH
        # The full runner reads Settings from the environment; scope this provider
        # selection to this CLI process, never write the user's .env.
        import os
        os.environ["LLM_PROVIDER"] = "gemini"
        os.environ["LLM_TEMPERATURE"] = "0"
        os.environ["LLM_MAX_OUTPUT_TOKENS"] = "768"
        try:
            full = run_answer_evaluation(DATASET_PATH, DEFAULT_MANIFEST_PATH, FULL_PATH)
        except RuntimeError as exc:
            print(f"Full benchmark stopped: {exc}", file=sys.stderr)
            return 2
        print(json.dumps(full["metrics"], ensure_ascii=False, indent=2))
    print(json.dumps(artifact["summary"], ensure_ascii=False, indent=2))
    print(f"Focused gate passed: {artifact['selected']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
