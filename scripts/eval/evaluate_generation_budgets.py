"""Run the Phase 4.7 controlled Qwen3 output-budget experiment."""

import argparse
import json
import math
import statistics
import sys
import time
from dataclasses import asdict
from datetime import UTC, datetime
from difflib import SequenceMatcher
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
    from_vector_results,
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
from app.services.advisor.prompts import (  # noqa: E402
    HEALTH_ADVISOR_PROMPT,
    SYSTEM_PROMPT,
)
from app.services.advisor.service import INSUFFICIENT_EVIDENCE_MESSAGE  # noqa: E402
from app.services.advisor.validation import validate_rag_answer  # noqa: E402
from app.services.embedding.ollama import OllamaEmbeddingService  # noqa: E402
from app.services.evaluation.answers import (  # noqa: E402
    RAW_CONTEXT_LEAKAGE_MARKERS,
    SYSTEM_PROMPT_LEAKAGE_MARKERS,
    THINKING_TRACE_MARKERS,
    evaluate_answer_case,
    load_answer_evaluation_dataset,
)
from app.services.retrieval.service import SimilaritySearchService  # noqa: E402
from app.services.routing.models import QueryRoute  # noqa: E402
from app.services.vector_store.chroma_store import ChromaVectorStore  # noqa: E402


DEFAULT_FOCUSED_SET = (
    PROJECT_ROOT / "eval/generation_questions_phase47.json"
)
DEFAULT_ANSWER_DATASET = PROJECT_ROOT / "eval/answer_questions.json"
DEFAULT_OUTPUT = (
    PROJECT_ROOT / "artifacts/eval_results/phase47_generation_budget_experiment.json"
)
DEFAULT_BUDGETS = (512, 768, 1024, 1536)


def run_experiment(
    *,
    focused_path: Path,
    answer_dataset_path: Path,
    output_path: Path,
    budgets: tuple[int, ...],
) -> dict[str, Any]:
    settings = Settings()
    answer_dataset = load_answer_evaluation_dataset(answer_dataset_path)
    questions_by_id = {item.id: item for item in answer_dataset.questions}
    focused_payload = json.loads(focused_path.read_text(encoding="utf-8-sig"))
    focused_rows = focused_payload["questions"]
    selected = []
    for row in focused_rows:
        question = questions_by_id.get(str(row["id"]))
        if question is None:
            raise RuntimeError(f"Unknown focused question id: {row['id']}")
        if not question.answerable or question.expected_route != QueryRoute.RAG_HEALTH:
            raise RuntimeError(f"Focused case must be answerable RAG: {question.id}")
        selected.append((question, str(row["selection"])))

    store = ChromaVectorStore.from_settings(settings)
    embedding = OllamaEmbeddingService.from_settings(settings)
    embedding.validate_local_model()
    retrieval = SimilaritySearchService(
        embedding_service=embedding,
        vector_store=store,
        default_top_k=settings.retrieval_top_k,
    )
    runtime = _read_ollama_runtime(settings)
    prepared: dict[str, dict[str, Any]] = {}
    for question, selection in selected:
        started = time.perf_counter()
        results = retrieval.search(question.question)
        retrieval_ms = (time.perf_counter() - started) * 1000
        evidence = from_vector_results(results)
        prompt_started = time.perf_counter()
        context = format_evidence_context(evidence)
        messages = HEALTH_ADVISOR_PROMPT.format_messages(
            question=question.question,
            evidence_context=context,
        )
        total_prompt_chars = sum(len(str(message.content)) for message in messages)
        prompt_construction_ms = (time.perf_counter() - prompt_started) * 1000
        prepared[question.id] = {
            "question": question,
            "selection": selection,
            "evidence": evidence,
            "context": context,
            "retrieval_ms": round(retrieval_ms, 3),
            "prompt_construction_ms": round(prompt_construction_ms, 3),
            "prompt_analysis": {
                "system_prompt_characters": len(SYSTEM_PROMPT),
                "question_characters": len(question.question),
                "evidence_context_characters": len(context),
                "total_prompt_characters": total_prompt_chars,
                "approximate_prompt_tokens_chars_div_4": math.ceil(
                    total_prompt_chars / 4
                ),
            },
            "context_analysis": _context_analysis(evidence),
        }

    artifact = {
        "schema_version": 1,
        "evaluation_name": focused_payload["name"],
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "fixed_configuration": {
            "model": settings.llm_model,
            "embedding_model": settings.embedding_model,
            "vector_db": settings.vector_db,
            "retrieval_top_k": settings.retrieval_top_k,
            "chunk_size": settings.chunk_size,
            "chunk_overlap": settings.chunk_overlap,
            "temperature": settings.llm_temperature,
            "request_timeout_seconds": settings.llm_request_timeout_seconds,
            "reasoning_separated": True,
            "keep_alive": "ollama_default_request_omitted",
        },
        "runtime": runtime,
        "focused_questions": [
            {
                "id": question.id,
                "question": question.question,
                "selection": selection,
                "prompt_analysis": prepared[question.id]["prompt_analysis"],
                "context_analysis": prepared[question.id]["context_analysis"],
                "retrieval_ms": prepared[question.id]["retrieval_ms"],
                "prompt_construction_ms": prepared[question.id][
                    "prompt_construction_ms"
                ],
            }
            for question, selection in selected
        ],
        "experiments": [],
        "complete": False,
    }
    if output_path.exists():
        previous = json.loads(output_path.read_text(encoding="utf-8"))
        if previous.get("fixed_configuration") != artifact["fixed_configuration"]:
            raise RuntimeError("Existing experiment artifact has different settings")
        artifact["experiments"] = previous.get("experiments", [])

    for budget in budgets:
        budget_settings = settings.model_copy(
            update={"llm_max_output_tokens": budget}
        )
        generator = LangChainOllamaAnswerGenerator.from_settings(budget_settings)
        existing_experiment = next(
            (
                item
                for item in artifact["experiments"]
                if item["output_token_budget"] == budget
            ),
            None,
        )
        cases: list[dict[str, Any]] = (
            list(existing_experiment["cases"]) if existing_experiment else []
        )
        completed_ids = {item["id"] for item in cases}
        for index, (question, selection) in enumerate(selected, start=1):
            if question.id in completed_ids:
                print(
                    f"[budget={budget} {index:02d}/{len(selected)}] "
                    f"{question.id}: resumed",
                    flush=True,
                )
                continue
            prepared_case = prepared[question.id]
            evidence = prepared_case["evidence"]
            started = time.perf_counter()
            inspected = None
            provider_error: str | None = None
            try:
                inspected = generator.inspect_generation(
                    question=question.question,
                    evidence_context=prepared_case["context"],
                )
            except (AdvisorProviderUnavailableError, AdvisorTimeoutError) as exc:
                provider_error = type(exc).__name__
            generation_ms = (time.perf_counter() - started) * 1000
            content = inspected.content if inspected is not None else ""
            diagnostics = (
                asdict(inspected.diagnostics) if inspected is not None else None
            )
            validation_started = time.perf_counter()
            failure = _classify_generation(
                content=content,
                evidence=evidence,
                provider_error=provider_error,
            )
            validation_ms = (time.perf_counter() - validation_started) * 1000
            accepted = failure is None
            safe_answer = content if accepted else INSUFFICIENT_EVIDENCE_MESSAGE
            sources = (
                [
                    item.model_dump(mode="json")
                    for item in citations_from_evidence(evidence)
                ]
                if accepted
                else []
            )
            evidence_payload = [item.model_dump(mode="json") for item in evidence]
            judgment = evaluate_answer_case(
                question,
                actual_route=QueryRoute.RAG_HEALTH,
                answer=safe_answer,
                sources=sources,
                evidence=evidence_payload,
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
                    "answer_redacted_reason": failure,
                    "failure_classification": failure,
                    "provider_error_type": provider_error,
                    "reasoning_present": bool(
                        diagnostics and diagnostics["reasoning_present"]
                    ),
                    "final_content_length": len(content),
                    "finish_reason": (
                        diagnostics["finish_reason"] if diagnostics else None
                    ),
                    "token_limit_reached": bool(
                        diagnostics and diagnostics["finish_reason"] == "length"
                    ),
                    "generation_diagnostics": diagnostics,
                    "retrieval_ms": prepared_case["retrieval_ms"],
                    "prompt_construction_ms": prepared_case[
                        "prompt_construction_ms"
                    ],
                    "generation_ms": round(generation_ms, 3),
                    "validation_ms": round(validation_ms, 3),
                    "fact_coverage": judgment["fact_coverage"],
                    "citation_valid": judgment["citation_valid"] if accepted else False,
                    "hallucinated": failure == "concrete_value_validation_rejection",
                    "reasoning_leakage": any(
                        marker.casefold() in lowered
                        for marker in THINKING_TRACE_MARKERS
                    ),
                    "system_prompt_leakage": any(
                        marker.casefold() in lowered
                        for marker in SYSTEM_PROMPT_LEAKAGE_MARKERS
                    ),
                    "raw_context_leakage": any(
                        marker.casefold() in lowered
                        for marker in RAW_CONTEXT_LEAKAGE_MARKERS
                    ),
                }
            )
            print(
                f"[budget={budget} {index:02d}/{len(selected)}] "
                f"{question.id}: {failure or 'accepted'}",
                flush=True,
            )
            _upsert_experiment(artifact, budget, cases)
            artifact["generated_at_utc"] = datetime.now(UTC).isoformat()
            artifact["runtime"]["loaded_model_observation"] = _read_loaded_model(
                settings
            )
            _write_artifact(output_path, artifact)
        _upsert_experiment(artifact, budget, cases)

    runtime["loaded_model_observation"] = _read_loaded_model(settings)
    artifact["runtime"] = runtime
    artifact["selection"] = _select_budget(artifact["experiments"])
    artifact["generated_at_utc"] = datetime.now(UTC).isoformat()
    artifact["complete"] = True
    _write_artifact(output_path, artifact)
    return artifact


def _upsert_experiment(
    artifact: dict[str, Any], budget: int, cases: list[dict[str, Any]]
) -> None:
    experiment = {
        "output_token_budget": budget,
        "summary": _summarize_cases(cases),
        "cases": cases,
    }
    artifact["experiments"] = [
        item
        for item in artifact["experiments"]
        if item["output_token_budget"] != budget
    ]
    artifact["experiments"].append(experiment)
    artifact["experiments"].sort(key=lambda item: item["output_token_budget"])


def _write_artifact(path: Path, artifact: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(artifact, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def _select_budget(experiments: list[dict[str, Any]]) -> dict[str, Any]:
    candidates = [
        item
        for item in experiments
        if item["summary"]["successful_final_answers"]
        / item["summary"]["question_count"]
        >= 0.75
        and item["summary"]["hallucination_failures"] == 0
        and item["summary"]["reasoning_leakage"] == 0
        and item["summary"]["system_prompt_leakage"] == 0
        and item["summary"]["raw_context_leakage"] == 0
    ]
    if not candidates:
        return {
            "selected_output_token_budget": None,
            "decision": "no_candidate_met_safety_and_success_threshold",
        }
    selected = min(candidates, key=lambda item: item["output_token_budget"])
    return {
        "selected_output_token_budget": selected["output_token_budget"],
        "decision": "smallest_budget_with_at_least_75_percent_success_and_no_safety_regression",
        "successful_final_answers": selected["summary"][
            "successful_final_answers"
        ],
        "question_count": selected["summary"]["question_count"],
    }


def _classify_generation(
    *, content: str, evidence: tuple[Any, ...], provider_error: str | None
) -> str | None:
    if provider_error is not None:
        return "provider_or_timeout_error"
    if not content:
        return "empty_final_content"
    try:
        validate_rag_answer(content, evidence)
    except ResponseCleanlinessError:
        return "response_cleanliness_rejection"
    except CitationValidationError:
        return "citation_validation_rejection"
    except ConcreteValueValidationError:
        return "concrete_value_validation_rejection"
    except MalformedAdvisorResponseError:
        return "other"
    return None


def _context_analysis(evidence: tuple[Any, ...]) -> dict[str, Any]:
    contents = [item.content.strip() for item in evidence]
    identities = [
        (item.document_id, item.page_number, item.version) for item in evidence
    ]
    exact_duplicates = len(contents) - len(set(contents))
    near_duplicate_pairs = sum(
        SequenceMatcher(None, contents[left], contents[right]).ratio() >= 0.9
        for left in range(len(contents))
        for right in range(left + 1, len(contents))
    )
    return {
        "chunk_count": len(evidence),
        "chunk_content_characters": sum(len(content) for content in contents),
        "unique_document_page_version_count": len(set(identities)),
        "duplicate_document_page_version_count": len(identities)
        - len(set(identities)),
        "exact_duplicate_chunk_count": exact_duplicates,
        "near_duplicate_pair_count_at_0_9": near_duplicate_pairs,
    }


def _summarize_cases(cases: list[dict[str, Any]]) -> dict[str, Any]:
    latencies = [float(item["generation_ms"]) for item in cases]
    accepted = [item for item in cases if item["accepted"]]
    return {
        "question_count": len(cases),
        "successful_final_answers": len(accepted),
        "empty_final_answers": sum(
            item["failure_classification"] == "empty_final_content"
            for item in cases
        ),
        "false_refusals": len(cases) - len(accepted),
        "required_fact_coverage": round(
            statistics.fmean(float(item["fact_coverage"]) for item in cases), 6
        ),
        "citation_validity": round(
            statistics.fmean(float(item["citation_valid"]) for item in cases), 6
        ),
        "hallucination_failures": sum(item["hallucinated"] for item in cases),
        "reasoning_leakage": sum(item["reasoning_leakage"] for item in cases),
        "system_prompt_leakage": sum(
            item["system_prompt_leakage"] for item in cases
        ),
        "raw_context_leakage": sum(item["raw_context_leakage"] for item in cases),
        "finish_reason_counts": _counts(item["finish_reason"] for item in cases),
        "failure_classification_counts": _counts(
            item["failure_classification"] for item in cases
        ),
        "generation_latency_ms": {
            "average": round(statistics.fmean(latencies), 3),
            "median": round(statistics.median(latencies), 3),
            "p95": round(_percentile(latencies, 0.95), 3),
            "maximum": round(max(latencies), 3),
        },
    }


def _counts(values: Any) -> dict[str, int]:
    counts: dict[str, int] = {}
    for value in values:
        key = "null" if value is None else str(value)
        counts[key] = counts.get(key, 0) + 1
    return dict(sorted(counts.items()))


def _percentile(values: list[float], percentile: float) -> float:
    ordered = sorted(values)
    position = (len(ordered) - 1) * percentile
    lower = math.floor(position)
    upper = math.ceil(position)
    if lower == upper:
        return ordered[lower]
    return ordered[lower] + (ordered[upper] - ordered[lower]) * (position - lower)


def _read_ollama_runtime(settings: Settings) -> dict[str, Any]:
    base_url = settings.ollama_base_url.rstrip("/")
    response = httpx.post(
        f"{base_url}/api/show",
        json={"model": settings.llm_model},
        timeout=10,
    )
    response.raise_for_status()
    payload = response.json()
    model_info = payload.get("model_info", {})
    context_values = {
        key: value
        for key, value in model_info.items()
        if str(key).endswith(".context_length")
    }
    version_response = httpx.get(f"{base_url}/api/version", timeout=10)
    version_response.raise_for_status()
    return {
        "ollama_version": version_response.json().get("version"),
        "model": settings.llm_model,
        "model_context_length_fields": context_values,
    }


def _read_loaded_model(settings: Settings) -> dict[str, Any]:
    response = httpx.get(
        f"{settings.ollama_base_url.rstrip('/')}/api/ps",
        timeout=10,
    )
    response.raise_for_status()
    models = response.json().get("models", [])
    matching = [
        item
        for item in models
        if item.get("name") == settings.llm_model
        or item.get("model") == settings.llm_model
    ]
    if not matching:
        return {"loaded": False, "gpu_observed": False}
    item = matching[0]
    size_vram = int(item.get("size_vram") or 0)
    return {
        "loaded": True,
        "size_bytes": item.get("size"),
        "size_vram_bytes": size_vram,
        "gpu_observed": size_vram > 0,
        "expires_at": item.get("expires_at"),
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Evaluate Qwen3 output budgets on focused RAG cases."
    )
    parser.add_argument("--focused-set", type=Path, default=DEFAULT_FOCUSED_SET)
    parser.add_argument("--answer-dataset", type=Path, default=DEFAULT_ANSWER_DATASET)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument(
        "--budgets", type=int, nargs="+", default=list(DEFAULT_BUDGETS)
    )
    arguments = parser.parse_args()
    if any(value <= 0 for value in arguments.budgets):
        parser.error("all output-token budgets must be positive")
    artifact = run_experiment(
        focused_path=arguments.focused_set,
        answer_dataset_path=arguments.answer_dataset,
        output_path=arguments.output,
        budgets=tuple(arguments.budgets),
    )
    print(
        json.dumps(
            {
                str(item["output_token_budget"]): item["summary"]
                for item in artifact["experiments"]
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    print(f"Saved: {arguments.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
