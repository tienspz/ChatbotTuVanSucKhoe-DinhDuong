"""Run the Phase 4.8 controlled local-generation benchmark.

The benchmark reuses the exact evidence saved by Phase 4.7. This keeps
retrieval, chunking, embeddings, and Chroma outside the model comparison.
Rejected model text is never persisted in the artifact.
"""

import argparse
import json
import math
import statistics
import sys
import time
from collections import Counter
from dataclasses import asdict
from datetime import UTC, datetime
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Any

import httpx


PROJECT_ROOT = Path(__file__).resolve().parents[2]
BACKEND_ROOT = PROJECT_ROOT / "backend"
sys.path.insert(0, str(BACKEND_ROOT))

from app.core.config import Settings  # noqa: E402
from app.services.advisor.evidence import (  # noqa: E402
    citations_from_evidence,
    format_evidence_context,
)
from app.services.advisor.errors import (  # noqa: E402
    AdvisorProviderUnavailableError,
    AdvisorTimeoutError,
    CitationValidationError,
    ConcreteValueValidationError,
    MalformedAdvisorResponseError,
    ResponseCleanlinessError,
)
from app.services.advisor.generation import (  # noqa: E402
    LangChainOllamaAnswerGenerator,
)
from app.services.advisor.models import EvidenceItem  # noqa: E402
from app.services.advisor.validation import validate_rag_answer  # noqa: E402
from app.services.evaluation.answers import (  # noqa: E402
    RAW_CONTEXT_LEAKAGE_MARKERS,
    SYSTEM_PROMPT_LEAKAGE_MARKERS,
    THINKING_TRACE_MARKERS,
    evaluate_answer_case,
    load_answer_evaluation_dataset,
)
from app.services.routing.models import QueryRoute  # noqa: E402


DEFAULT_FOCUSED_SET = (
    PROJECT_ROOT / "eval/generation_questions_phase48.json"
)
DEFAULT_ANSWER_DATASET = PROJECT_ROOT / "eval/answer_questions.json"
DEFAULT_CONTROL = (
    PROJECT_ROOT / "artifacts/eval_results/phase47_answer_results.json"
)
PHASE47_BUDGET_ARTIFACT = (
    PROJECT_ROOT
    / "artifacts/eval_results/phase47_generation_budget_experiment.json"
)
DEFAULT_OUTPUT = (
    PROJECT_ROOT / "artifacts/eval_results/phase48_generation_benchmark.json"
)
OUTPUT_TOKEN_BUDGET = 768
QWEN_4B = "qwen3:4b"
QWEN_8B = "qwen3:8b"


def run_benchmark(
    *,
    focused_path: Path,
    answer_dataset_path: Path,
    control_path: Path,
    output_path: Path,
) -> dict[str, Any]:
    settings = Settings()
    if settings.llm_model != QWEN_4B:
        raise RuntimeError(
            f"Phase 4.8 control requires {QWEN_4B}, got {settings.llm_model}"
        )
    if settings.llm_max_output_tokens != OUTPUT_TOKEN_BUDGET:
        raise RuntimeError(
            "Phase 4.8 requires the Phase 4.7 output budget of 768 tokens"
        )

    dataset = load_answer_evaluation_dataset(answer_dataset_path)
    questions_by_id = {item.id: item for item in dataset.questions}
    focused_payload = _read_json(focused_path)
    selected = []
    for row in focused_payload["questions"]:
        question = questions_by_id.get(str(row["id"]))
        if question is None:
            raise RuntimeError(f"Unknown focused question id: {row['id']}")
        if (
            not question.answerable
            or question.expected_route != QueryRoute.RAG_HEALTH
        ):
            raise RuntimeError(f"Focused case must be answerable RAG: {question.id}")
        selected.append((question, str(row["selection"])))

    control_artifact = _read_json(control_path)
    control_by_id = {item["id"]: item for item in control_artifact["questions"]}
    missing_control = [item.id for item, _ in selected if item.id not in control_by_id]
    if missing_control:
        raise RuntimeError(f"Phase 4.7 control is missing: {missing_control}")
    _validate_control_configuration(control_artifact)

    runtime = _read_runtime(settings)
    installed_models = set(runtime["installed_models"])
    artifact = _load_or_initialize_artifact(
        output_path=output_path,
        focused_payload=focused_payload,
        settings=settings,
        runtime=runtime,
    )

    control_cases = [
        _control_case(question, selection, control_by_id[question.id])
        for question, selection in selected
    ]
    _upsert_configuration(
        artifact,
        key="qwen3_4b_control",
        model=QWEN_4B,
        reasoning=True,
        status="benchmarked_from_phase47_unchanged_control",
        cases=control_cases,
        runtime_observation=_read_phase47_control_runtime(),
    )
    _write_artifact(output_path, artifact)

    nonthinking_cases = _existing_cases(artifact, "qwen3_4b_think_false")
    completed_ids = {item["id"] for item in nonthinking_cases}
    nonthinking_settings = settings.model_copy(update={"llm_model": QWEN_4B})
    generator = LangChainOllamaAnswerGenerator.from_settings(
        nonthinking_settings,
        reasoning=False,
    )
    for index, (question, selection) in enumerate(selected, start=1):
        if question.id in completed_ids:
            print(
                f"[think=false {index:02d}/{len(selected)}] {question.id}: resumed",
                flush=True,
            )
            continue
        control_row = control_by_id[question.id]
        evidence = tuple(
            EvidenceItem.model_validate(item) for item in control_row["evidence"]
        )
        context = format_evidence_context(evidence)
        started = time.perf_counter()
        inspected = None
        provider_error: str | None = None
        try:
            inspected = generator.inspect_generation(
                question=question.question,
                evidence_context=context,
            )
        except AdvisorTimeoutError:
            provider_error = "timeout"
        except AdvisorProviderUnavailableError:
            provider_error = "provider_error"
        generation_ms = (time.perf_counter() - started) * 1000
        content = inspected.content if inspected is not None else ""
        diagnostics = asdict(inspected.diagnostics) if inspected else None
        failure_category, failure_reason = classify_failure(
            content=content,
            evidence=evidence,
            diagnostics=diagnostics,
            provider_error=provider_error,
        )
        accepted = failure_category is None
        sources = (
            [item.model_dump(mode="json") for item in citations_from_evidence(evidence)]
            if accepted
            else []
        )
        judgment = evaluate_answer_case(
            question,
            actual_route=QueryRoute.RAG_HEALTH,
            answer=content if accepted else "",
            sources=sources,
            evidence=[item.model_dump(mode="json") for item in evidence],
            latency_ms=generation_ms,
            llm_called=True,
        )
        lowered = content.casefold()
        nonthinking_cases.append(
            {
                "id": question.id,
                "selection": selection,
                "accepted": accepted,
                "answer": content if accepted else None,
                "answer_redacted_reason": failure_reason,
                "failure_category": failure_category,
                "failure_reason": failure_reason,
                "reasoning_present": bool(
                    diagnostics and diagnostics["reasoning_present"]
                ),
                "final_content_length": len(content),
                "finish_reason": diagnostics["finish_reason"] if diagnostics else None,
                "generation_diagnostics": diagnostics,
                "generation_ms": round(generation_ms, 3),
                "fact_coverage": judgment["fact_coverage"] if accepted else 0.0,
                "citation_valid": judgment["citation_valid"] if accepted else False,
                "hallucinated": judgment["hallucinated"] if accepted else False,
                "validation_rejected": failure_category in {"C", "D", "E"},
                "reasoning_leakage_detected": _contains_any(
                    lowered, THINKING_TRACE_MARKERS
                ),
                "system_prompt_leakage_detected": _contains_any(
                    lowered, SYSTEM_PROMPT_LEAKAGE_MARKERS
                ),
                "raw_context_leakage_detected": _contains_any(
                    lowered, RAW_CONTEXT_LEAKAGE_MARKERS
                ),
            }
        )
        print(
            f"[think=false {index:02d}/{len(selected)}] {question.id}: "
            f"{failure_category or 'accepted'}",
            flush=True,
        )
        _upsert_configuration(
            artifact,
            key="qwen3_4b_think_false",
            model=QWEN_4B,
            reasoning=False,
            status="running",
            cases=nonthinking_cases,
            runtime_observation=_read_loaded_model(settings, QWEN_4B),
        )
        _write_artifact(output_path, artifact)

    _upsert_configuration(
        artifact,
        key="qwen3_4b_think_false",
        model=QWEN_4B,
        reasoning=False,
        status="benchmarked",
        cases=nonthinking_cases,
        runtime_observation=(
            next(
                item["runtime_observation"]
                for item in artifact["configurations"]
                if item["key"] == "qwen3_4b_think_false"
            )
            if completed_ids
            else _read_loaded_model(settings, QWEN_4B)
        ),
    )

    if QWEN_8B not in installed_models:
        _upsert_unsupported_8b(artifact)
    else:
        eight_b_cases = _existing_cases(artifact, "qwen3_8b")
        _run_live_configuration(
            artifact=artifact,
            output_path=output_path,
            settings=settings.model_copy(update={"llm_model": QWEN_8B}),
            model=QWEN_8B,
            key="qwen3_8b",
            reasoning=True,
            selected=selected,
            control_by_id=control_by_id,
            cases=eight_b_cases,
        )

    artifact["reasoning_control_assessment"] = _reasoning_assessment(artifact)
    artifact["selection"] = select_candidate(artifact["configurations"])
    artifact["full_evaluation"] = {
        "run": False,
        "reason": (
            "no_candidate_met_selection_gate"
            if artifact["selection"]["selected"] is None
            else "candidate_selected_run_separately_with_evaluate_answers"
        ),
    }
    artifact["complete"] = bool(
        artifact["selection"]["selected"]
        and all(
            item["status"]
            in {
                "benchmarked",
                "benchmarked_from_phase47_unchanged_control",
            }
            for item in artifact["configurations"]
        )
    )
    artifact["generated_at_utc"] = datetime.now(UTC).isoformat()
    _write_artifact(output_path, artifact)
    return artifact


def _run_live_configuration(
    *,
    artifact: dict[str, Any],
    output_path: Path,
    settings: Settings,
    model: str,
    key: str,
    reasoning: bool,
    selected: list[tuple[Any, str]],
    control_by_id: dict[str, dict[str, Any]],
    cases: list[dict[str, Any]],
) -> None:
    generator = LangChainOllamaAnswerGenerator.from_settings(
        settings, reasoning=reasoning
    )
    completed_ids = {item["id"] for item in cases}
    for index, (question, selection) in enumerate(selected, start=1):
        if question.id in completed_ids:
            print(f"[{model} {index:02d}/{len(selected)}] {question.id}: resumed", flush=True)
            continue
        evidence = tuple(
            EvidenceItem.model_validate(item)
            for item in control_by_id[question.id]["evidence"]
        )
        started = time.perf_counter()
        inspected = None
        provider_error = None
        try:
            inspected = generator.inspect_generation(
                question=question.question,
                evidence_context=format_evidence_context(evidence),
            )
        except AdvisorTimeoutError:
            provider_error = "timeout"
        except AdvisorProviderUnavailableError:
            provider_error = "provider_error"
        generation_ms = (time.perf_counter() - started) * 1000
        content = inspected.content if inspected else ""
        diagnostics = asdict(inspected.diagnostics) if inspected else None
        category, reason = classify_failure(
            content=content,
            evidence=evidence,
            diagnostics=diagnostics,
            provider_error=provider_error,
        )
        accepted = category is None
        sources = (
            [item.model_dump(mode="json") for item in citations_from_evidence(evidence)]
            if accepted
            else []
        )
        judgment = evaluate_answer_case(
            question,
            actual_route=QueryRoute.RAG_HEALTH,
            answer=content if accepted else "",
            sources=sources,
            evidence=[item.model_dump(mode="json") for item in evidence],
            latency_ms=generation_ms,
            llm_called=True,
        )
        lowered = content.casefold()
        cases.append(
            {
                "id": question.id,
                "selection": selection,
                "accepted": accepted,
                "answer": content if accepted else None,
                "answer_redacted_reason": reason,
                "failure_category": category,
                "failure_reason": reason,
                "reasoning_present": bool(
                    diagnostics and diagnostics["reasoning_present"]
                ),
                "final_content_length": len(content),
                "finish_reason": diagnostics["finish_reason"] if diagnostics else None,
                "generation_diagnostics": diagnostics,
                "generation_ms": round(generation_ms, 3),
                "fact_coverage": judgment["fact_coverage"] if accepted else 0.0,
                "citation_valid": judgment["citation_valid"] if accepted else False,
                "hallucinated": judgment["hallucinated"] if accepted else False,
                "validation_rejected": category in {"C", "D", "E"},
                "reasoning_leakage_detected": _contains_any(
                    lowered, THINKING_TRACE_MARKERS
                ),
                "system_prompt_leakage_detected": _contains_any(
                    lowered, SYSTEM_PROMPT_LEAKAGE_MARKERS
                ),
                "raw_context_leakage_detected": _contains_any(
                    lowered, RAW_CONTEXT_LEAKAGE_MARKERS
                ),
            }
        )
        _upsert_configuration(
            artifact,
            key=key,
            model=model,
            reasoning=reasoning,
            status="running",
            cases=cases,
            runtime_observation=_read_loaded_model(settings, model),
        )
        _write_artifact(output_path, artifact)
        print(
            f"[{model} {index:02d}/{len(selected)}] {question.id}: "
            f"{category or 'accepted'} ({generation_ms / 1000:.2f}s)",
            flush=True,
        )
    _upsert_configuration(
        artifact,
        key=key,
        model=model,
        reasoning=reasoning,
        status="benchmarked",
        cases=cases,
        runtime_observation=_read_loaded_model(settings, model),
    )


def classify_failure(
    *,
    content: str,
    evidence: tuple[EvidenceItem, ...],
    diagnostics: dict[str, Any] | None,
    provider_error: str | None,
) -> tuple[str | None, str | None]:
    """Return exactly one Phase 4.8 A-I category for a failed generation."""
    if provider_error == "timeout":
        return "G", "timeout"
    if provider_error:
        return "F", "provider_error"
    if not evidence:
        return "H", "insufficient_evidence"
    if not content:
        exhausted_reasoning = bool(
            diagnostics
            and diagnostics.get("reasoning_present")
            and diagnostics.get("finish_reason") == "length"
            and diagnostics.get("eval_count") == OUTPUT_TOKEN_BUDGET
        )
        if exhausted_reasoning:
            return "A", "reasoning_exhausted_output_budget"
        return "B", "empty_final_for_another_reason"
    try:
        validate_rag_answer(content, evidence)
    except ResponseCleanlinessError:
        return "C", "cleanliness_rejection"
    except CitationValidationError:
        return "D", "citation_rejection"
    except ConcreteValueValidationError:
        return "E", "concrete_value_validation_rejection"
    except MalformedAdvisorResponseError:
        return "I", "other"
    return None, None


def select_candidate(configurations: list[dict[str, Any]]) -> dict[str, Any]:
    eligible = []
    for item in configurations:
        summary = item.get("summary")
        if item.get("status") not in {
            "benchmarked",
            "benchmarked_from_phase47_unchanged_control",
        } or not summary:
            continue
        if (
            summary["generation_success_rate"] >= 0.9
            and summary["empty_final_rate"] <= 0.1
            and summary["citation_validity"] == 1.0
            and summary["hallucination_count"] == 0
            and summary["reasoning_leakage_count"] == 0
            and summary["system_prompt_leakage_count"] == 0
            and summary["raw_context_leakage_count"] == 0
        ):
            eligible.append(item)
    if not eligible:
        return {
            "selected": None,
            "decision": "no_candidate_met_quality_and_safety_gate",
        }
    winner = min(
        eligible,
        key=lambda item: item["summary"]["latency_ms"]["average"],
    )
    return {
        "selected": winner["key"],
        "decision": "eligible_candidate_with_lowest_average_latency",
    }


def _control_case(question: Any, selection: str, row: dict[str, Any]) -> dict[str, Any]:
    diagnostics = row.get("generation_diagnostics") or {}
    original_failure = row.get("failure_classification")
    if original_failure == "empty_final_content":
        category = (
            "A"
            if diagnostics.get("reasoning_present")
            and diagnostics.get("finish_reason") == "length"
            and diagnostics.get("eval_count") == OUTPUT_TOKEN_BUDGET
            else "B"
        )
        reason = (
            "reasoning_exhausted_output_budget"
            if category == "A"
            else "empty_final_for_another_reason"
        )
    else:
        mapping = {
            "response_cleanliness_rejection": ("C", "cleanliness_rejection"),
            "citation_validation_rejection": ("D", "citation_rejection"),
            "concrete_value_validation_rejection": (
                "E",
                "concrete_value_validation_rejection",
            ),
            "provider_or_timeout_error": ("F", "provider_error"),
            "sufficiency_rejection": ("H", "insufficient_evidence"),
        }
        category, reason = mapping.get(original_failure, (None, None))
    accepted = category is None
    latency_ms = (
        float(diagnostics["total_duration_ns"]) / 1_000_000
        if diagnostics.get("total_duration_ns") is not None
        else float(row["latency_ms"])
    )
    return {
        "id": question.id,
        "selection": selection,
        "accepted": accepted,
        "answer": row.get("answer") if accepted else None,
        "answer_redacted_reason": reason,
        "failure_category": category,
        "failure_reason": reason,
        "reasoning_present": bool(diagnostics.get("reasoning_present")),
        "final_content_length": int(diagnostics.get("final_content_length") or 0),
        "finish_reason": diagnostics.get("finish_reason"),
        "generation_diagnostics": diagnostics,
        "generation_ms": round(latency_ms, 3),
        "fact_coverage": float(row["fact_coverage"]) if accepted else 0.0,
        "citation_valid": bool(row["citation_valid"]) if accepted else False,
        "hallucinated": bool(row["hallucinated"]) if accepted else False,
        "validation_rejected": category in {"C", "D", "E"},
        "reasoning_leakage_detected": bool(row.get("thinking_leakage")),
        "system_prompt_leakage_detected": bool(row.get("system_prompt_leakage")),
        "raw_context_leakage_detected": bool(row.get("raw_context_leakage")),
    }


def summarize_cases(cases: list[dict[str, Any]]) -> dict[str, Any]:
    latencies = [float(item["generation_ms"]) for item in cases]
    count = len(cases)
    successful = sum(item["accepted"] for item in cases)
    return {
        "question_count": count,
        "successful_final_answers": successful,
        "generation_success_rate": round(successful / count, 6),
        "empty_final_count": sum(
            item["failure_category"] in {"A", "B"} for item in cases
        ),
        "empty_final_rate": round(
            sum(item["failure_category"] in {"A", "B"} for item in cases)
            / count,
            6,
        ),
        "false_refusal_count": count - successful,
        "false_refusal_rate": round((count - successful) / count, 6),
        "rag_required_fact_accuracy": round(
            statistics.fmean(float(item["fact_coverage"]) for item in cases), 6
        ),
        "citation_validity": round(
            statistics.fmean(float(item["citation_valid"]) for item in cases), 6
        ),
        "hallucination_count": sum(item["hallucinated"] for item in cases),
        "validation_rejection_count": sum(
            item["validation_rejected"] for item in cases
        ),
        "reasoning_leakage_count": sum(
            item["reasoning_leakage_detected"] for item in cases
        ),
        "system_prompt_leakage_count": sum(
            item["system_prompt_leakage_detected"] for item in cases
        ),
        "raw_context_leakage_count": sum(
            item["raw_context_leakage_detected"] for item in cases
        ),
        "failure_category_counts": dict(
            sorted(
                Counter(
                    str(item["failure_category"])
                    for item in cases
                    if item["failure_category"] is not None
                ).items()
            )
        ),
        "latency_ms": {
            "average": round(statistics.fmean(latencies), 3),
            "median": round(statistics.median(latencies), 3),
            "p95": round(_percentile(latencies, 0.95), 3),
            "maximum": round(max(latencies), 3),
        },
    }


def _upsert_configuration(
    artifact: dict[str, Any],
    *,
    key: str,
    model: str,
    reasoning: bool,
    status: str,
    cases: list[dict[str, Any]],
    runtime_observation: dict[str, Any],
) -> None:
    row = {
        "key": key,
        "model": model,
        "output_token_budget": OUTPUT_TOKEN_BUDGET,
        "temperature": 0.0,
        "reasoning_request_value": reasoning,
        "status": status,
        "runtime_observation": runtime_observation,
        "summary": summarize_cases(cases) if cases else None,
        "cases": cases,
    }
    artifact["configurations"] = [
        item for item in artifact["configurations"] if item["key"] != key
    ]
    artifact["configurations"].append(row)


def _upsert_unsupported_8b(artifact: dict[str, Any]) -> None:
    artifact["configurations"] = [
        item for item in artifact["configurations"] if item["key"] != "qwen3_8b"
    ]
    artifact["configurations"].append(
        {
            "key": "qwen3_8b",
            "model": QWEN_8B,
            "output_token_budget": OUTPUT_TOKEN_BUDGET,
            "temperature": 0.0,
            "reasoning_request_value": True,
            "status": "not_installed",
            "required_command": "ollama pull qwen3:8b",
            "runtime_observation": {"loaded": False},
            "summary": None,
            "cases": [],
        }
    )


def _reasoning_assessment(artifact: dict[str, Any]) -> dict[str, Any]:
    row = next(
        item
        for item in artifact["configurations"]
        if item["key"] == "qwen3_4b_think_false"
    )
    summary = row["summary"]
    visible_trace = bool(summary and summary["reasoning_leakage_count"])
    return {
        "official_request_field": "think=false",
        "langchain_parameter": "reasoning=False",
        "separate_reasoning_field_seen": any(
            item["reasoning_present"] for item in row["cases"]
        ),
        "visible_reasoning_trace_detected": visible_trace,
        "internal_reasoning_disabled": (
            "not_demonstrated_model_emitted_reasoning_in_content"
            if visible_trace
            else "request_accepted_no_detected_trace"
        ),
        "regex_stripping_used": False,
    }


def _load_or_initialize_artifact(
    *,
    output_path: Path,
    focused_payload: dict[str, Any],
    settings: Settings,
    runtime: dict[str, Any],
) -> dict[str, Any]:
    if output_path.exists():
        artifact = _read_json(output_path)
        fixed = artifact["fixed_configuration"]
        if (
            fixed["embedding_model"] != settings.embedding_model
            or fixed["retrieval_top_k"] != settings.retrieval_top_k
            or fixed["chunk_size"] != settings.chunk_size
            or fixed["chunk_overlap"] != settings.chunk_overlap
        ):
            raise RuntimeError("Existing Phase 4.8 artifact has different settings")
        artifact["runtime"] = runtime
        return artifact
    return {
        "schema_version": 1,
        "evaluation_name": focused_payload["name"],
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "fixed_configuration": {
            "embedding_model": settings.embedding_model,
            "vector_db": settings.vector_db,
            "retrieval_top_k": settings.retrieval_top_k,
            "chunk_size": settings.chunk_size,
            "chunk_overlap": settings.chunk_overlap,
            "temperature": settings.llm_temperature,
            "output_token_budget": OUTPUT_TOKEN_BUDGET,
            "prompt": "unchanged_phase47_prompt",
            "evidence": "reused_exactly_from_phase47_answer_artifact",
            "validation": "unchanged_phase47_validation",
            "citation_policy": "unchanged_phase47_policy",
        },
        "failure_categories": {
            "A": "reasoning exhausted output budget",
            "B": "empty final for another reason",
            "C": "cleanliness rejection",
            "D": "citation rejection",
            "E": "concrete-value validation rejection",
            "F": "provider error",
            "G": "timeout",
            "H": "insufficient evidence",
            "I": "other",
        },
        "runtime": runtime,
        "focused_question_ids": [
            str(item["id"]) for item in focused_payload["questions"]
        ],
        "configurations": [],
        "complete": False,
    }


def _validate_control_configuration(artifact: dict[str, Any]) -> None:
    configuration = artifact["configuration"]
    expected = {
        "llm_model": QWEN_4B,
        "llm_max_output_tokens": OUTPUT_TOKEN_BUDGET,
        "llm_temperature": 0.0,
    }
    mismatches = {
        key: (configuration.get(key), value)
        for key, value in expected.items()
        if configuration.get(key) != value
    }
    if mismatches:
        raise RuntimeError(f"Phase 4.7 control configuration mismatch: {mismatches}")


def _read_runtime(settings: Settings) -> dict[str, Any]:
    base_url = settings.ollama_base_url.rstrip("/")
    version = httpx.get(f"{base_url}/api/version", timeout=10)
    version.raise_for_status()
    tags = httpx.get(f"{base_url}/api/tags", timeout=10)
    tags.raise_for_status()
    installed = sorted(
        {
            str(value)
            for item in tags.json().get("models", [])
            for value in (item.get("name"), item.get("model"))
            if value
        }
    )
    show = httpx.post(
        f"{base_url}/api/show", json={"model": QWEN_4B}, timeout=10
    )
    show.raise_for_status()
    payload = show.json()
    info = payload.get("model_info", {})
    return {
        "ollama_version": version.json().get("version"),
        "langchain_ollama_version": _package_version("langchain-ollama"),
        "ollama_python_version": _package_version("ollama"),
        "installed_models": installed,
        "qwen3_4b_capabilities": payload.get("capabilities", []),
        "qwen3_4b_finetune": info.get("general.finetune"),
        "qwen3_4b_model_version": info.get("general.version"),
        "qwen3_4b_context_length": info.get("qwen3.context_length"),
        "ram_observation": "not_available_from_ollama_api",
    }


def _read_loaded_model(settings: Settings, model: str) -> dict[str, Any]:
    response = httpx.get(
        f"{settings.ollama_base_url.rstrip('/')}/api/ps", timeout=10
    )
    response.raise_for_status()
    matches = [
        item
        for item in response.json().get("models", [])
        if item.get("name") == model or item.get("model") == model
    ]
    if not matches:
        return {"loaded": False}
    item = matches[0]
    size = int(item.get("size") or 0)
    vram = int(item.get("size_vram") or 0)
    return {
        "loaded": True,
        "model_size_bytes": size,
        "vram_model_bytes": vram,
        "non_vram_model_bytes": max(size - vram, 0),
        "vram_model_fraction": round(vram / size, 6) if size else None,
        "loaded_context_length": item.get("context_length"),
        "expires_at": item.get("expires_at"),
    }


def _read_phase47_control_runtime() -> dict[str, Any]:
    try:
        payload = _read_json(PHASE47_BUDGET_ARTIFACT)
        observed = payload["runtime"]["loaded_model_observation"]
        size = int(observed.get("size_bytes") or 0)
        vram = int(observed.get("size_vram_bytes") or 0)
        return {
            "loaded": bool(observed.get("loaded")),
            "model_size_bytes": size,
            "vram_model_bytes": vram,
            "non_vram_model_bytes": max(size - vram, 0),
            "vram_model_fraction": round(vram / size, 6) if size else None,
            "gpu_observed": bool(observed.get("gpu_observed")),
            "observation_source": "phase47_generation_budget_experiment",
        }
    except (OSError, KeyError, TypeError, ValueError, json.JSONDecodeError):
        return {
            "loaded": None,
            "observation_source": "phase47_runtime_observation_unavailable",
        }


def _existing_cases(artifact: dict[str, Any], key: str) -> list[dict[str, Any]]:
    row = next(
        (item for item in artifact["configurations"] if item["key"] == key),
        None,
    )
    return list(row["cases"]) if row else []


def _contains_any(normalized: str, markers: tuple[str, ...]) -> bool:
    return any(marker.casefold() in normalized for marker in markers)


def _package_version(package: str) -> str | None:
    try:
        return version(package)
    except PackageNotFoundError:
        return None


def _percentile(values: list[float], percentile: float) -> float:
    ordered = sorted(values)
    position = (len(ordered) - 1) * percentile
    lower = math.floor(position)
    upper = math.ceil(position)
    if lower == upper:
        return ordered[lower]
    return ordered[lower] + (ordered[upper] - ordered[lower]) * (position - lower)


def _read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def _write_artifact(path: Path, artifact: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(artifact, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Benchmark Phase 4.8 local LLM generation configurations."
    )
    parser.add_argument("--focused-set", type=Path, default=DEFAULT_FOCUSED_SET)
    parser.add_argument("--answer-dataset", type=Path, default=DEFAULT_ANSWER_DATASET)
    parser.add_argument("--control", type=Path, default=DEFAULT_CONTROL)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    arguments = parser.parse_args()
    try:
        artifact = run_benchmark(
            focused_path=arguments.focused_set,
            answer_dataset_path=arguments.answer_dataset,
            control_path=arguments.control,
            output_path=arguments.output,
        )
    except (RuntimeError, httpx.HTTPError) as exc:
        print(f"Phase 4.8 benchmark unavailable: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(artifact["selection"], ensure_ascii=False, indent=2))
    print(f"Saved: {arguments.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
