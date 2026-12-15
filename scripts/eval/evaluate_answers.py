"""Run a live answer evaluation with local retrieval and configured generation."""

import argparse
import hashlib
import json
import sys
import time
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx


PROJECT_ROOT = Path(__file__).resolve().parents[2]
BACKEND_ROOT = PROJECT_ROOT / "backend"
sys.path.insert(0, str(BACKEND_ROOT))

from app.core.config import Settings  # noqa: E402
from app.services.advisor.evidence import (  # noqa: E402
    evidence_groups_by_source,
    from_structured_result,
    from_vector_results,
)
from app.services.advisor.generation import (  # noqa: E402
    AnswerGenerator,
    GenerationDiagnostics,
)
from app.services.advisor.errors import (  # noqa: E402
    AdvisorError,
    AdvisorProviderUnavailableError,
    AdvisorTimeoutError,
    MalformedAdvisorResponseError,
)
from app.services.advisor.providers import build_answer_generator  # noqa: E402
from app.services.advisor.validation import validate_rag_answer  # noqa: E402
from app.services.advisor.models import EvidenceItem, EvidenceType  # noqa: E402
from app.services.advisor.service import (  # noqa: E402
    INSUFFICIENT_EVIDENCE_MESSAGE,
    HealthAdvisorService,
)
from app.services.advice.enforcer import PolicyEnforcer  # noqa: E402
from app.services.advice.policy import load_policy  # noqa: E402
from app.services.advice.router import IntentRouter  # noqa: E402
from app.rag.config import (  # noqa: E402
    CHROMA_DIR,
    COLLECTION_NAME,
    EMBED_MODEL,
    HYBRID_ENABLED,
    QUERY_EXPANSION_ENABLED,
    QUERY_TRANSLATION_ENABLED,
    RERANK_ENABLED,
    RERANKER_SCORE_THRESHOLD,
    RRF_K,
    TOP_K,
)
from app.rag.vectorstore import collection_count  # noqa: E402
from app.services.retrieval.rag_search import RagKnowledgeSearchService  # noqa: E402
from app.services.retrieval.query_translation import (  # noqa: E402
    query_translation_configuration,
)
from app.services.evaluation.answers import (  # noqa: E402
    calculate_answer_metrics,
    evaluate_answer_case,
    load_answer_evaluation_dataset,
    policy_refusal_texts,
)
from app.services.evaluation.gemini import summarize_provider_metrics  # noqa: E402
from app.services.routing.models import QueryRoute  # noqa: E402
from app.services.structured.query_service import (  # noqa: E402
    StructuredHealthQueryService,
    StructuredQueryResult,
)
from app.services.vector_store.models import VectorSearchResult  # noqa: E402


DEFAULT_DATASET_PATH = PROJECT_ROOT / "eval/answer_questions.json"
DEFAULT_OUTPUT_PATH = (
    PROJECT_ROOT / "artifacts/eval_results/baseline_answer_results.json"
)
DEFAULT_MANIFEST_PATH = PROJECT_ROOT / "artifacts/structured_data/manifests/health-nutrition-vn.json"
RETRIEVAL_BASELINE_PATH = (
    PROJECT_ROOT / "artifacts/eval_results/baseline_retrieval_results.json"
)
RETRIEVAL_REFERENCE_PATHS = (
    RETRIEVAL_BASELINE_PATH,
    PROJECT_ROOT / "artifacts/eval_results/current_retrieval_results.json",
    PROJECT_ROOT / "artifacts/eval_results/full_corpus_retrieval_results.json",
    PROJECT_ROOT / "artifacts/eval_results/baseline_retrieval_eval.json",
    PROJECT_ROOT / "artifacts/eval_results/hybrid_trans_retrieval_eval.json",
    PROJECT_ROOT / "artifacts/eval_results/hybrid_no_trans_retrieval_eval.json",
    PROJECT_ROOT / "artifacts/eval_results/hybrid_rerank_retrieval_eval.json",
)


def _is_unmeasured_provider_error(error: Exception) -> bool:
    return isinstance(error, (AdvisorProviderUnavailableError, AdvisorTimeoutError))


def _measurement_status(
    *, translation_failed: bool, provider_unavailable: bool
) -> str:
    return (
        "CHƯA ĐO"
        if translation_failed or provider_unavailable
        else "MEASURED"
    )


def _should_retry_case(item: dict[str, Any]) -> bool:
    return item.get("measurement_status") == "CHƯA ĐO"


def _validate_answer_resume(
    artifact: dict[str, Any],
    *,
    dataset_sha256: str,
    configuration: dict[str, Any],
) -> None:
    checkpoint_hash = artifact.get("dataset_sha256")
    if checkpoint_hash is not None and checkpoint_hash != dataset_sha256:
        raise RuntimeError("Cannot resume: dataset hash differs from checkpoint.")
    previous_configuration = artifact.get("configuration")
    if not isinstance(previous_configuration, dict):
        raise RuntimeError("Cannot resume: checkpoint configuration is missing.")
    for key in (
        "llm_provider",
        "llm_model",
        "query_translation",
        "embedding_model",
        "chroma_collection",
        "runtime_flags",
        "gemini_max_retries",
        "gemini_retry_base_seconds",
        "gemini_retry_max_delay_seconds",
    ):
        if previous_configuration.get(key) != configuration.get(key):
            raise RuntimeError(f"Cannot resume: {key} differs from checkpoint.")


def _validate_answer_checkpoint_question(
    question: Any, checkpoint_row: dict[str, Any]
) -> None:
    for key, value in question.model_dump(mode="json").items():
        if checkpoint_row.get(key) != value:
            raise RuntimeError(
                f"Cannot resume: saved question data differs for {question.id}."
            )


def _normalize_answer_checkpoint_row(row: dict[str, Any]) -> dict[str, Any]:
    normalized = dict(row)
    if "provider_unavailable" not in normalized:
        normalized["provider_unavailable"] = False
    return normalized


def _write_answer_checkpoint(
    output_path: Path, artifact: dict[str, Any]
) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = output_path.with_suffix(output_path.suffix + ".tmp")
    temporary_path.write_text(
        json.dumps(artifact, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    temporary_path.replace(output_path)


def _build_answer_artifact(
    *,
    dataset: Any,
    dataset_sha256: str,
    settings: Settings,
    configuration: dict[str, Any],
    evaluated: list[dict[str, Any]],
) -> dict[str, Any]:
    artifact: dict[str, Any] = {
        "schema_version": 1,
        "evaluation_name": dataset.name,
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "dataset_sha256": dataset_sha256,
        "configuration": configuration,
        "definitions": {
            "fact_coverage": (
                "Expected fact matched by an acceptable phrase, or by the same "
                "value+unit pairs with the same direction word, or by at least "
                "70% of its content words, after Unicode/case/decimal normalization."
            ),
            "citation_accuracy": "References map to returned sources; returned sources map to evidence and match expected document/page/provenance; no fabricated URL.",
            "hallucination": "Final answer introduces a concrete number, percentage, fraction, date-like value, or food code absent from supplied evidence.",
            "refusal": "Final answer exactly matches one of the fixed refusal messages (insufficient evidence, medical safety, emergency).",
            "judge": "Deterministic rules only; no LLM-as-judge.",
        },
        "metrics": calculate_answer_metrics(evaluated),
        "measurement_summary": {
            "case_count": len(evaluated),
            "dataset_question_count": len(dataset.questions),
            "all_cases_recorded": len(evaluated) == len(dataset.questions),
            "translation_failed_count": sum(
                item["translation_failed"] for item in evaluated
            ),
            "provider_unavailable_count": sum(
                item["provider_unavailable"] and not item["translation_failed"]
                for item in evaluated
            ),
            "measurement_status_counts": {
                status: sum(
                    item["measurement_status"] == status for item in evaluated
                )
                for status in ("MEASURED", "CHƯA ĐO")
            },
        },
        "questions": evaluated,
    }
    if settings.llm_provider == "gemini":
        artifact["provider_summary"] = summarize_provider_metrics(
            [
                row["provider_metrics"]
                for row in evaluated
                if row.get("provider_metrics")
            ]
        )
    return artifact


class RecordingStructuredService:
    def __init__(self, delegate: StructuredHealthQueryService) -> None:
        self._delegate = delegate
        self.last_result: StructuredQueryResult | None = None

    def query(
        self, query: str, history: tuple[object, ...] | list[object] = ()
    ) -> StructuredQueryResult:
        self.last_result = self._delegate.query(query, history=history)
        return self.last_result


class RecordingRetrievalService:
    def __init__(self, delegate: object) -> None:
        self._delegate = delegate
        self.last_results: tuple[VectorSearchResult, ...] = ()
        self.last_latency_ms = 0.0
        self.last_translation_error_type: str | None = None
        self.last_translation_diagnostics: dict[str, Any] | None = None

    def search(
        self, query: str, **kwargs: object
    ) -> tuple[VectorSearchResult, ...]:
        started = time.perf_counter()
        self.last_translation_error_type = None
        try:
            self.last_results = self._delegate.search(query, **kwargs)
            return self.last_results
        finally:
            self.last_latency_ms = (time.perf_counter() - started) * 1000
            self.last_translation_error_type = getattr(
                self._delegate, "last_translation_error_type", None
            )
            self.last_translation_diagnostics = getattr(
                self._delegate, "last_diagnostics", None
            )

    def translate_query(self, query: str) -> str | None:
        """Expose the delegate's translation so the sufficiency gate sees it.

        Without this method the gate fell back to Vietnamese-only terms and
        refused questions whose evidence is English, while production (no
        recording wrapper) passed them. The harness measured another pipeline.
        """
        translate = getattr(self._delegate, "translate_query", None)
        return translate(query) if callable(translate) else None


class RecordingAnswerGenerator:
    def __init__(self, delegate: AnswerGenerator) -> None:
        self._delegate = delegate
        self.called = False
        self.last_diagnostics: GenerationDiagnostics | None = None
        self.last_provider_metrics: dict[str, Any] | None = None

    def generate(self, *, question: str, evidence_context: str) -> str:
        self.called = True
        self.last_diagnostics = None
        self.last_provider_metrics = None
        try:
            return self._delegate.generate(
                question=question,
                evidence_context=evidence_context,
            )
        finally:
            self.last_diagnostics = getattr(
                self._delegate, "last_diagnostics", None
            )
            self.last_provider_metrics = getattr(self._delegate, "last_provider_metrics", None)


def verify_live_stack(settings: Settings, vector_count: int) -> dict[str, Any]:
    """Fail clearly without downloading models or mutating the vector store."""
    try:
        response = httpx.get(
            f"{settings.ollama_base_url.rstrip('/')}/api/tags",
            timeout=10,
        )
        response.raise_for_status()
        models = {
            name
            for item in response.json().get("models", [])
            for name in (item.get("name"), item.get("model"))
            if name
        }
    except (httpx.HTTPError, ValueError) as exc:
        raise RuntimeError(
            f"Ollama is unavailable at {settings.ollama_base_url}; "
            "start Ollama before live evaluation."
        ) from exc
    required_models = []
    if settings.llm_provider == "ollama":
        required_models.append(settings.llm_model)
    expected_counts = _recorded_vector_counts()
    if vector_count <= 0:
        raise RuntimeError("The configured Chroma collection is empty")
    if expected_counts and vector_count not in expected_counts:
        raise RuntimeError(
            f"Chroma vector count changed: expected one of {sorted(expected_counts)}, "
            f"got {vector_count}. "
            "Investigate indexing before answer evaluation."
        )
    return {
        "ollama_base_url": settings.ollama_base_url,
        "installed_models": sorted(models),
        "llm_model": (
            settings.gemini_model if settings.llm_provider == "gemini" else settings.llm_model
        ),
        "embedding_model": EMBED_MODEL,
        "chroma_collection": COLLECTION_NAME,
        "vector_count": vector_count,
        "expected_vector_count": vector_count if expected_counts else None,
        "runtime_flags": {
            "hybrid": HYBRID_ENABLED,
            "translation": QUERY_TRANSLATION_ENABLED,
            "query_expansion": QUERY_EXPANSION_ENABLED,
            "reranker": RERANK_ENABLED,
            "reranker_score_threshold": RERANKER_SCORE_THRESHOLD,
            "rrf_k": RRF_K,
        },
    }


def run_answer_evaluation(
    dataset_path: Path,
    manifest_path: Path,
    output_path: Path,
    pause_seconds: float = 0.0,
    resume: bool = False,
) -> dict[str, Any]:
    if output_path.exists() and not resume:
        raise FileExistsError(
            f"Refusing to overwrite existing evaluation artifact: {output_path}"
        )
    settings = Settings()
    configured_generator = build_answer_generator(settings)
    dataset = load_answer_evaluation_dataset(dataset_path)
    dataset_sha256 = hashlib.sha256(dataset_path.read_bytes()).hexdigest()
    live_stack = verify_live_stack(
        settings,
        collection_count(persist_directory=CHROMA_DIR, collection_name=COLLECTION_NAME),
    )
    translator = None
    try:
        from app.services.retrieval.query_translation import QueryTranslationService

        query_translation = QueryTranslationService.from_settings(settings)
        translator = query_translation.translate
    except Exception:  # provider offline: dense branch still runs
        translator = None
    retrieval = RecordingRetrievalService(
        RagKnowledgeSearchService(
            default_top_k=TOP_K,
            persist_directory=CHROMA_DIR,
            collection_name=COLLECTION_NAME,
            translator=translator,
            diagnostics_enabled=True,
            fail_on_translation_error=True,
        )
    )
    generator = RecordingAnswerGenerator(
        configured_generator
    )
    policy = load_policy(settings.advice_policy_path)
    refusal_messages = policy_refusal_texts(policy)
    advisor = HealthAdvisorService(
        structured_query_service=None,
        retrieval_service=retrieval,  # type: ignore[arg-type]
        answer_generator=generator,
        policy_enforcer=PolicyEnforcer(policy, router=IntentRouter(policy)),
        max_context_tokens=settings.max_context_tokens,
    )

    configuration = {
        **live_stack,
        "llm_provider": settings.llm_provider,
        "vector_db": "chroma",
        "retrieval_top_k": TOP_K,
        "chunk_size": settings.chunk_size,
        "chunk_overlap": settings.chunk_overlap,
        "llm_temperature": settings.llm_temperature,
        "llm_max_output_tokens": settings.llm_max_output_tokens,
        "retrieval_score_threshold": settings.retrieval_score_threshold,
        "query_translation": query_translation_configuration(settings),
        "evaluation_strict_translation": True,
    }
    if settings.llm_provider == "gemini":
        configuration.update(
            gemini_max_retries=settings.gemini_max_retries,
            gemini_retry_base_seconds=settings.gemini_retry_base_seconds,
            gemini_retry_max_delay_seconds=settings.gemini_retry_max_delay_seconds,
        )

    evaluated_by_id: dict[str, dict[str, Any]] = {}
    if output_path.exists():
        try:
            checkpoint = json.loads(output_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise RuntimeError("Cannot resume: checkpoint is unreadable.") from exc
        _validate_answer_resume(
            checkpoint,
            dataset_sha256=dataset_sha256,
            configuration=configuration,
        )
        checkpoint_questions = checkpoint.get("questions")
        if not isinstance(checkpoint_questions, list):
            raise RuntimeError("Cannot resume: checkpoint questions are missing.")
        questions_by_id = {question.id: question for question in dataset.questions}
        for item in checkpoint_questions:
            if not isinstance(item, dict) or item.get("id") not in questions_by_id:
                raise RuntimeError("Cannot resume: checkpoint contains an unknown case.")
            if item["id"] in evaluated_by_id:
                raise RuntimeError("Cannot resume: checkpoint contains duplicate cases.")
            _validate_answer_checkpoint_question(
                questions_by_id[item["id"]],
                item,
            )
            evaluated_by_id[item["id"]] = _normalize_answer_checkpoint_row(item)

    for index, question in enumerate(dataset.questions, start=1):
        previous = evaluated_by_id.get(question.id)
        if resume and previous is not None and not _should_retry_case(previous):
            print(
                f"[{index:02d}/{len(dataset.questions)}] "
                f"{question.id}: already measured",
                flush=True,
            )
            continue
        retrieval.last_results = ()
        retrieval.last_latency_ms = 0.0
        retrieval.last_translation_error_type = None
        retrieval.last_translation_diagnostics = None
        generator.called = False
        generator.last_diagnostics = None
        generator.last_provider_metrics = None
        started = time.perf_counter()
        execution_error: str | None = None
        blocked_thinking = False
        translation_failed = False
        provider_unavailable = False
        try:
            answer = advisor.answer(
                question.question,
                history=question.history,
                include_debug=True,
            )
        except (AdvisorProviderUnavailableError, AdvisorTimeoutError) as exc:
            answer = None
            execution_error = f"{type(exc).__name__}: {exc}"
            provider_unavailable = _is_unmeasured_provider_error(exc)
        except AdvisorError as exc:
            answer = None
            execution_error = f"{type(exc).__name__}: {exc}"
            blocked_thinking = isinstance(exc, MalformedAdvisorResponseError)
        translation_failed = retrieval.last_translation_error_type is not None
        latency_ms = (time.perf_counter() - started) * 1000
        actual_route = answer.route if answer is not None else QueryRoute.UNKNOWN
        evidence = _recorded_evidence(
            actual_route,
            None,
            retrieval.last_results,
        )
        sources = (
            [item.model_dump(mode="json") for item in answer.sources]
            if answer is not None
            else []
        )
        revalidation_ms = None
        if answer is not None and generator.called and answer.sources:
            validation_started = time.perf_counter()
            try:
                # The final answer renumbers labels to display order, so it must
                # be re-validated against evidence in that same order.
                validate_rag_answer(
                    answer.answer,
                    _evidence_in_citation_order(evidence, answer.sources),
                )
            except AdvisorError as exc:
                # A final answer that no longer passes strict validation is a
                # recorded failure, not a reason to abort the whole run.
                execution_error = f"{type(exc).__name__}: {exc}"
            revalidation_ms = (time.perf_counter() - validation_started) * 1000
        judgment = evaluate_answer_case(
            question,
            actual_route=actual_route,
            answer=answer.answer if answer is not None else "",
            sources=sources,
            evidence=[item.model_dump(mode="json") for item in evidence],
            latency_ms=latency_ms,
            llm_called=generator.called,
            refusal_messages=refusal_messages,
        )
        if execution_error is not None:
            judgment["execution_error"] = execution_error
            causes = list(judgment["failure_causes"])
            if translation_failed:
                causes = [cause for cause in causes if cause != "llm_generation"]
                causes.append("query_translation")
            else:
                causes.append("llm_generation")
            judgment["failure_causes"] = list(dict.fromkeys(causes))
        else:
            judgment["execution_error"] = None
        if blocked_thinking:
            judgment["thinking_leakage"] = True
            judgment["cleanliness_violations"] = [
                *judgment["cleanliness_violations"],
                "reasoning_marker_rejected",
            ]
        stored_answer = answer.answer if answer is not None else None
        answer_redacted_reason = None
        if judgment["thinking_leakage"]:
            stored_answer = None
            answer_redacted_reason = "reasoning_leakage"
        row = {
                **question.model_dump(mode="json"),
                "answer": stored_answer,
                "answer_redacted_reason": answer_redacted_reason,
                "sources": sources,
                "evidence": [item.model_dump(mode="json") for item in evidence],
                "evidence_count": (
                    answer.evidence_count if answer is not None else len(evidence)
                ),
                "advisor_debug": (
                    answer.debug.model_dump(mode="json")
                    if answer is not None and answer.debug is not None
                    else None
                ),
                "generation_diagnostics": (
                    asdict(generator.last_diagnostics)
                    if generator.last_diagnostics is not None
                    else None
                ),
                "provider_metrics": generator.last_provider_metrics,
                "latency_breakdown_ms": {
                    "retrieval": round(retrieval.last_latency_ms, 3),
                    "prompt_construction": (
                        generator.last_diagnostics.prompt_construction_ms
                        if generator.last_diagnostics else None
                    ),
                    "provider_round_trip": (
                        generator.last_diagnostics.provider_round_trip_ms
                        if generator.last_diagnostics else None
                    ),
                    "output_validation_remeasurement": (
                        round(revalidation_ms, 3) if revalidation_ms is not None else None
                    ),
                    "total_rag_request": round(latency_ms, 3) if generator.called else None,
                },
                "failure_classification": _classify_live_failure(
                    answerable=question.answerable,
                    refused=bool(answer and answer.answer == INSUFFICIENT_EVIDENCE_MESSAGE),
                    translation_failed=translation_failed,
                    debug_reason=(
                        answer.debug.sufficiency_reason
                        if answer is not None and answer.debug is not None
                        else None
                    ),
                    execution_error=execution_error,
                ),
                "translation_failed": translation_failed,
                "provider_unavailable": provider_unavailable,
                "translation_failure_type": (
                    retrieval.last_translation_error_type if translation_failed else None
                ),
                "measurement_status": _measurement_status(
                    translation_failed=translation_failed,
                    provider_unavailable=provider_unavailable,
                ),
                "translation_diagnostics": retrieval.last_translation_diagnostics,
                **judgment,
            }
        evaluated_by_id[question.id] = row
        completed = [
            evaluated_by_id[item.id]
            for item in dataset.questions
            if item.id in evaluated_by_id
        ]
        _write_answer_checkpoint(
            output_path,
            _build_answer_artifact(
                dataset=dataset,
                dataset_sha256=dataset_sha256,
                settings=settings,
                configuration=configuration,
                evaluated=completed,
            ),
        )
        print(f"[{index:02d}/{len(dataset.questions)}] {question.id}", flush=True)
        # Optional pacing keeps provider rate limits from aborting a long run.
        if pause_seconds > 0 and index < len(dataset.questions):
            time.sleep(pause_seconds)

    evaluated = [
        evaluated_by_id[item.id]
        for item in dataset.questions
        if item.id in evaluated_by_id
    ]
    artifact = _build_answer_artifact(
        dataset=dataset,
        dataset_sha256=dataset_sha256,
        settings=settings,
        configuration=configuration,
        evaluated=evaluated,
    )
    _write_answer_checkpoint(output_path, artifact)
    return artifact


def recalculate_answer_artifact(
    dataset_path: Path,
    artifact_path: Path,
) -> dict[str, Any]:
    """Recompute deterministic judgments without making provider calls."""
    dataset = load_answer_evaluation_dataset(dataset_path)
    questions_by_id = {question.id: question for question in dataset.questions}
    artifact = json.loads(artifact_path.read_text(encoding="utf-8"))
    refusal_messages = policy_refusal_texts(
        load_policy(Settings().advice_policy_path)
    )
    evaluated = artifact["questions"]
    if {item["id"] for item in evaluated} != set(questions_by_id):
        raise RuntimeError("Saved artifact question IDs do not match the dataset")
    for item in evaluated:
        question = questions_by_id[item["id"]]
        execution_error = item.get("execution_error")
        judgment = evaluate_answer_case(
            question,
            actual_route=QueryRoute(item["actual_route"]),
            answer=item.get("answer") or "",
            sources=item["sources"],
            evidence=item["evidence"],
            latency_ms=item["latency_ms"],
            llm_called=item["llm_called"],
            refusal_messages=refusal_messages,
        )
        judgment["execution_error"] = execution_error
        if execution_error:
            judgment["failure_causes"] = list(
                dict.fromkeys([*judgment["failure_causes"], "llm_generation"])
            )
        if execution_error and execution_error.startswith(
            "MalformedAdvisorResponseError:"
        ):
            judgment["thinking_leakage"] = True
            judgment["cleanliness_violations"] = [
                *judgment["cleanliness_violations"],
                "reasoning_marker_rejected",
            ]
        item.update(judgment)
        if judgment["thinking_leakage"]:
            item["answer"] = None
            item["answer_redacted_reason"] = "reasoning_leakage"
        else:
            item["answer_redacted_reason"] = None
    artifact["metrics_recalculated_at_utc"] = datetime.now(UTC).isoformat()
    artifact["metrics"] = calculate_answer_metrics(evaluated)
    artifact_path.write_text(
        json.dumps(artifact, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return artifact


def _recorded_evidence(
    route: QueryRoute,
    structured: StructuredQueryResult | None,
    retrieval: tuple[VectorSearchResult, ...],
) -> tuple[EvidenceItem, ...]:
    if route == QueryRoute.RAG_HEALTH:
        return from_vector_results(retrieval)
    if structured is None or not structured.data:
        return ()
    evidence_type = (
        EvidenceType.STRUCTURED_NUTRITION
        if route == QueryRoute.STRUCTURED_NUTRITION
        else EvidenceType.STRUCTURED_BMI
    )
    return from_structured_result(
        data=structured.data,
        sources=structured.sources,
        evidence_type=evidence_type,
    )


def _evidence_in_citation_order(
    evidence: tuple[EvidenceItem, ...], sources: list[object]
) -> tuple[EvidenceItem, ...]:
    """Order evidence the way the final answer's ``[Nguồn N]`` labels refer to it."""
    groups = evidence_groups_by_source(evidence)
    ordered: list[EvidenceItem] = []
    for source in sources:
        for group in groups:
            head = group[0]
            if (
                head.document_id == getattr(source, "document_id", None)
                and head.title == getattr(source, "title", None)
                and head.page_number == getattr(source, "page_number", None)
                and head.source_url == getattr(source, "source_url", None)
                and head.version == getattr(source, "version", None)
            ):
                ordered.extend(group)
                break
    return tuple(ordered)


def _recorded_vector_counts() -> set[int]:
    counts: set[int] = set()
    for path in RETRIEVAL_REFERENCE_PATHS:
        try:
            artifact = json.loads(path.read_text(encoding="utf-8"))
            configuration = artifact["configuration"]
            if configuration.get("collection_name") in {
                "vlu_health_nutrition",
                COLLECTION_NAME,
            }:
                counts.add(int(configuration["indexed_chunk_count"]))
        except (OSError, KeyError, TypeError, ValueError, json.JSONDecodeError):
            continue
    return counts


def _classify_live_failure(
    *,
    answerable: bool,
    refused: bool,
    translation_failed: bool,
    debug_reason: str | None,
    execution_error: str | None,
) -> str | None:
    if translation_failed:
        return "query_translation_failed"
    if execution_error is not None:
        if execution_error.startswith(
            ("AdvisorProviderUnavailableError:", "AdvisorTimeoutError:")
        ):
            return "provider_or_timeout_error"
        return "other"
    if not answerable or not refused:
        return None
    known_generation_failures = {
        "empty_final_content",
        "response_cleanliness_rejection",
        "citation_validation_rejection",
        "concrete_value_validation_rejection",
    }
    if debug_reason in known_generation_failures:
        return debug_reason
    if debug_reason and (
        debug_reason.startswith("unsupported_marker:")
        or debug_reason
        in {
            "no_retrieved_evidence",
            "no_informative_query_terms",
            "insufficient_lexical_support",
        }
    ):
        return "sufficiency_rejection"
    return "other"


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Run live grounded-answer evaluation without an LLM judge."
    )
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET_PATH)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST_PATH)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT_PATH)
    parser.add_argument(
        "--recalculate-existing",
        action="store_true",
        help="Recompute deterministic judgments from an existing output artifact.",
    )
    parser.add_argument(
        "--pause-seconds",
        type=float,
        default=0.0,
        help="Sleep between live cases to stay under provider rate limits.",
    )
    parser.add_argument(
        "--resume",
        action="store_true",
        help="Resume from the output checkpoint, retrying only unmeasured cases.",
    )
    arguments = parser.parse_args()
    if arguments.recalculate_existing:
        artifact = recalculate_answer_artifact(arguments.dataset, arguments.output)
        print(json.dumps(artifact["metrics"], ensure_ascii=False, indent=2))
        print(f"Recalculated: {arguments.output}")
        return 0
    try:
        artifact = run_answer_evaluation(
            arguments.dataset,
            arguments.manifest,
            arguments.output,
            pause_seconds=max(0.0, arguments.pause_seconds),
            resume=arguments.resume,
        )
    except (RuntimeError, FileExistsError) as exc:
        print(f"Live answer evaluation unavailable: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(artifact["metrics"], ensure_ascii=False, indent=2))
    print(f"Saved: {arguments.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
