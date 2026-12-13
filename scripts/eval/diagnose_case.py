"""Capture read-only retrieval, sufficiency, and validation traces for selected cases."""

import argparse
import hashlib
import json
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / "backend"))

from app.core.config import Settings  # noqa: E402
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
from app.services.advice.enforcer import PolicyEnforcer  # noqa: E402
from app.services.advice.policy import load_policy  # noqa: E402
from app.services.advice.router import IntentRouter  # noqa: E402
from app.services.advisor.errors import (  # noqa: E402
    AdvisorRateLimitError,
    AdvisorProviderUnavailableError,
    AdvisorTimeoutError,
)
from app.services.advisor.evidence import from_vector_results  # noqa: E402
from app.services.advisor.providers import build_answer_generator  # noqa: E402
from app.services.advisor.retrieval_query import build_retrieval_query  # noqa: E402
from app.services.advisor.service import HealthAdvisorService  # noqa: E402
from app.services.advisor.sufficiency import (  # noqa: E402
    MIN_SEMANTIC_SUPPORT_SCORE,
    BaselineEvidenceSufficiencyPolicy,
)
from app.services.advisor.validation import validate_rag_answer  # noqa: E402
from app.services.evaluation.answers import load_answer_evaluation_dataset  # noqa: E402
from app.services.evaluation.retrieval import (  # noqa: E402
    EvaluationQuestion,
    judge_result,
    load_retrieval_evaluation_dataset,
)
from app.services.retrieval.query_translation import QueryTranslationService  # noqa: E402
from app.services.retrieval.rag_search import RagKnowledgeSearchService  # noqa: E402
from app.services.vector_store.models import VectorSearchResult  # noqa: E402

DEFAULT_DATASET = PROJECT_ROOT / "eval/answer_questions.json"
DEFAULT_OUTPUT = PROJECT_ROOT / "artifacts/eval_results/diagnose_case_p3.json"


class RecordingRetrievalService:
    def __init__(self, delegate: RagKnowledgeSearchService) -> None:
        self.delegate = delegate
        self.last_results: tuple[VectorSearchResult, ...] = ()
        self.last_query: str | None = None

    def search(self, query: str, **kwargs: object) -> tuple[VectorSearchResult, ...]:
        self.last_query = query
        self.last_results = self.delegate.search(query, **kwargs)
        return self.last_results

    def translate_query(self, query: str) -> str | None:
        return self.delegate.translate_query(query)


class RecordingAnswerGenerator:
    def __init__(self, delegate: object) -> None:
        self.delegate = delegate
        self.called = False

    def generate(self, *, question: str, evidence_context: str) -> str:
        self.called = True
        return self.delegate.generate(
            question=question, evidence_context=evidence_context
        )


def _selected_cases(dataset_path: Path) -> tuple[list[dict[str, Any]], str, str]:
    raw = dataset_path.read_bytes()
    payload = json.loads(raw.decode("utf-8-sig"))
    if "corpus_document_ids" in payload:
        dataset = load_retrieval_evaluation_dataset(dataset_path)
        return (
            [item.model_dump(mode="json") for item in dataset.questions],
            hashlib.sha256(raw).hexdigest(),
            "retrieval",
        )
    dataset = load_answer_evaluation_dataset(dataset_path)
    return (
        [item.model_dump(mode="json") for item in dataset.questions],
        hashlib.sha256(raw).hexdigest(),
        "answer",
    )


def _model_id(settings: Settings) -> str:
    return settings.gemini_model if settings.llm_provider == "gemini" else settings.llm_model


def _resume_configuration_error(
    previous: dict[str, Any],
    settings: Settings,
    expected_mode: str,
) -> str | None:
    configuration = previous.get("configuration", {})
    if configuration.get("provider") != settings.llm_provider:
        return "Cannot resume: provider differs from checkpoint."
    if configuration.get("model") != _model_id(settings):
        return "Cannot resume: model differs from checkpoint."
    if previous.get("run_mode") != expected_mode:
        return "Cannot resume: run mode differs from checkpoint."
    return None


def _is_rate_limited(exc: Exception) -> bool:
    current: BaseException | None = exc
    seen: set[int] = set()
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        if (
            isinstance(current, AdvisorRateLimitError)
            or getattr(current, "status_code", None) == 429
            or getattr(current, "code", None) == 429
            or "429" in str(current)
        ):
            return True
        current = current.__cause__ or current.__context__
    return False


def _exception_chain(exc: Exception) -> list[str]:
    chain: list[str] = []
    seen: set[int] = set()
    current: BaseException | None = exc
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        chain.append(type(current).__name__)
        current = current.__cause__ or current.__context__
    return chain


def _sufficiency_trace(
    question: str,
    evidence: tuple[Any, ...],
    *,
    translated_question: str | None,
    reason: str | None,
) -> dict[str, Any]:
    decision = BaselineEvidenceSufficiencyPolicy().evaluate(
        question, evidence, translated_question=translated_question
    )
    threshold = RERANKER_SCORE_THRESHOLD
    rerank_scores = [item.rerank_score for item in evidence]
    relevance_scores = [item.relevance_score for item in evidence]
    if reason == "expanded_lexical_support":
        branch = "lexical_support_pass"
    elif reason == "high_semantic_support":
        branch = "relevance_score_threshold_pass"
    elif reason == "below_reranker_threshold":
        branch = "reranker_score_threshold_block"
    elif reason == "insufficient_evidence_support":
        branch = "semantic_threshold_block"
    elif reason and reason.startswith(("unsupported_condition:", "unsupported_specificity:", "unsupported_marker:")):
        branch = "safety_specificity_block"
    else:
        branch = reason or "not_evaluated"
    return {
        "reason_from_answer": reason,
        "recomputed_reason": decision.reason,
        "recomputed_sufficient": decision.sufficient,
        "decision_branch": branch,
        "semantic_threshold": MIN_SEMANTIC_SUPPORT_SCORE,
        "relevance_scores_compared": relevance_scores,
        "semantic_scores_at_or_above_threshold": [
            score
            for score in relevance_scores
            if score is not None and score >= MIN_SEMANTIC_SUPPORT_SCORE
        ],
        "semantic_score_comparison_reached": reason
        in {"high_semantic_support", "insufficient_evidence_support"},
        "semantic_score_pass": any(
            score is not None and score >= MIN_SEMANTIC_SUPPORT_SCORE
            for score in relevance_scores
        ),
        "reranker_threshold": threshold,
        "rerank_scores": rerank_scores,
        "rerank_scores_at_or_above_threshold": (
            []
            if threshold is None
            else [
                score
                for score in rerank_scores
                if score is not None and score >= threshold
            ]
        ),
        "reranker_gate_enabled": threshold is not None,
        "reranker_gate_pass": (
            None
            if threshold is None
            else any(score is not None and score >= threshold for score in rerank_scores)
        ),
    }


def _ranked_results(
    results: tuple[VectorSearchResult, ...],
    evaluation_question: EvaluationQuestion,
) -> list[dict[str, Any]]:
    return [
        {
            "rank": rank,
            "chunk_id": item.chunk_id,
            "document_id": item.metadata.get("document_id"),
            "page": item.metadata.get("page_number"),
            "rrf_score": item.relevance_score,
            "rerank_score": item.metadata.get("rerank_score"),
            **judge_result(evaluation_question, item),
        }
        for rank, item in enumerate(results, start=1)
    ]


def _atomic_write(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = path.with_suffix(path.suffix + ".tmp")
    temporary_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    temporary_path.replace(path)


def _run_with_checkpoint(
    cases: list[dict[str, Any]],
    *,
    runner: Any,
    existing_cases: dict[str, dict[str, Any]],
    output: dict[str, Any],
    output_path: Path,
    resume: bool,
    pause_seconds: float,
) -> None:
    for index, case in enumerate(cases, start=1):
        previous = existing_cases.get(case["id"])
        if resume and previous and previous.get("status") == "measured":
            continue
        try:
            result = runner(case)
        except Exception as exc:
            result = {
                "id": case["id"],
                "status": "CHUA DO" if _is_rate_limited(exc) else "ERROR",
                "error_type": type(exc).__name__,
                "error_chain": _exception_chain(exc),
            }
        existing_cases[case["id"]] = result
        output["cases"] = [
            existing_cases[item["id"]]
            for item in cases
            if item["id"] in existing_cases
        ]
        _atomic_write(output_path, output)
        print(f"[{index:02d}/{len(cases)}] {case['id']}: {result['status']}")
        if pause_seconds and index < len(cases):
            time.sleep(pause_seconds)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--case-id", action="append", required=True)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--pause-seconds", type=float, default=0.0)
    parser.add_argument(
        "--retrieval-only",
        action="store_true",
        help="Trace retrieval and sufficiency without invoking answer generation.",
    )
    args = parser.parse_args()
    if args.pause_seconds < 0:
        parser.error("--pause-seconds must not be negative")

    cases, dataset_sha256, dataset_type = _selected_cases(args.dataset)
    if args.retrieval_only and dataset_type != "retrieval":
        parser.error("--retrieval-only requires a retrieval evaluation dataset.")
    selected_ids = set(args.case_id)
    selected = [item for item in cases if item["id"] in selected_ids]
    missing_ids = selected_ids - {item["id"] for item in selected}
    if missing_ids:
        parser.error("Unknown case ID(s): " + ", ".join(sorted(missing_ids)))

    settings = Settings()
    existing_cases: dict[str, dict[str, Any]] = {}
    if args.resume and args.output.exists():
        previous = json.loads(args.output.read_text(encoding="utf-8"))
        if previous.get("dataset_sha256") != dataset_sha256:
            parser.error("Cannot resume: dataset hash differs from checkpoint.")
        expected_mode = "retrieval_only" if args.retrieval_only else "advisor"
        resume_error = _resume_configuration_error(
            previous, settings, expected_mode
        )
        if resume_error:
            parser.error(resume_error)
        existing_cases = {
            item["id"]: item for item in previous.get("cases", [])
        }

    translator = None
    translation_setup_error: str | None = None
    try:
        translator = QueryTranslationService.from_settings(settings).translate
    except AdvisorProviderUnavailableError as exc:
        translation_setup_error = type(exc).__name__

    retrieval_delegate = RagKnowledgeSearchService(
        default_top_k=TOP_K,
        persist_directory=CHROMA_DIR,
        collection_name=COLLECTION_NAME,
        translator=translator,
        diagnostics_enabled=True,
    )
    retrieval = RecordingRetrievalService(retrieval_delegate)

    configuration = {
        "provider": settings.llm_provider,
        "model": _model_id(settings),
        "embedding_model": EMBED_MODEL,
        "collection": COLLECTION_NAME,
        "top_k": TOP_K,
        "hybrid_enabled": HYBRID_ENABLED,
        "query_translation_enabled": QUERY_TRANSLATION_ENABLED,
        "query_expansion_enabled": QUERY_EXPANSION_ENABLED,
        "reranker_enabled": RERANK_ENABLED,
        "reranker_score_threshold": RERANKER_SCORE_THRESHOLD,
        "rrf_k": RRF_K,
        "translation_setup_error": translation_setup_error,
    }
    output = {
        "schema_version": 1,
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "dataset_path": args.dataset.as_posix(),
        "dataset_sha256": dataset_sha256,
        "run_mode": "retrieval_only" if args.retrieval_only else "advisor",
        "configuration": configuration,
        "cases": list(existing_cases.values()),
    }

    if args.retrieval_only:
        def run_retrieval_case(case: dict[str, Any]) -> dict[str, Any]:
            retrieval.last_results = ()
            retrieval.last_query = None
            retrieval_delegate.last_diagnostics = None
            rewritten = build_retrieval_query(
                case["question"], case.get("history", [])
            )
            started = time.perf_counter()
            results = retrieval.search(rewritten.query)
            translated = retrieval.translate_query(case["question"])
            sufficiency_translation_error = (
                retrieval_delegate.last_translation_error_type
            )
            sufficiency_translation_rate_limited = (
                retrieval_delegate.last_translation_rate_limited
            )
            evidence = from_vector_results(results)
            decision = BaselineEvidenceSufficiencyPolicy().evaluate(
                case["question"],
                evidence,
                translated_question=translated,
            )
            reason = decision.reason
            trace = _sufficiency_trace(
                case["question"],
                evidence,
                translated_question=translated,
                reason=reason,
            )
            evaluation_question = EvaluationQuestion.model_validate(case)
            ranked = _ranked_results(results, evaluation_question)
            return {
                "id": case["id"],
                "category": case["category"],
                "answerable": case["answerable"],
                "status": (
                    "CHUA DO"
                    if translation_setup_error
                    or sufficiency_translation_rate_limited
                    or (retrieval_delegate.last_diagnostics or {}).get("translation_rate_limited")
                    else "measured"
                ),
                "question": case["question"],
                "history": case.get("history", []),
                "retrieval_query": rewritten.query,
                "retrieval_query_rewritten": rewritten.rewritten,
                "retrieval_query_reason": rewritten.reason,
                "translated_question_for_sufficiency": translated,
                "sufficiency_translation_error_type": sufficiency_translation_error,
                "sufficiency_translation_rate_limited": (
                    sufficiency_translation_rate_limited
                ),
                "expected_document": case.get("expected_document"),
                "expected_page": case.get("expected_page"),
                "retrieval": retrieval_delegate.last_diagnostics,
                "sufficiency": trace,
                "validator": {"checked": False, "result": "not_run_retrieval_only"},
                "results": ranked,
                "latency_ms": round((time.perf_counter() - started) * 1000, 3),
            }

        _run_with_checkpoint(
            selected,
            runner=run_retrieval_case,
            existing_cases=existing_cases,
            output=output,
            output_path=args.output,
            resume=args.resume,
            pause_seconds=args.pause_seconds,
        )
        return 0

    generator = RecordingAnswerGenerator(build_answer_generator(settings))
    policy = load_policy(settings.advice_policy_path)
    advisor = HealthAdvisorService(
        structured_query_service=None,
        retrieval_service=retrieval,
        answer_generator=generator,
        policy_enforcer=PolicyEnforcer(policy, router=IntentRouter(policy)),
        max_context_tokens=settings.max_context_tokens,
    )

    def run_case(case: dict[str, Any]) -> dict[str, Any]:
        retrieval.last_results = ()
        retrieval.last_query = None
        retrieval_delegate.last_diagnostics = None
        generator.called = False
        started = time.perf_counter()
        expected_document = case.get("expected_source_document") or case.get("expected_document")
        expected_page = case.get("expected_page")
        result: dict[str, Any] = {
            "id": case["id"],
            "status": "measured",
            "expected_document": expected_document,
            "expected_page": expected_page,
            "question": case["question"],
            "history": case.get("history", []),
            "translated_question": None,
            "retrieval_query": None,
            "retrieval": None,
            "sufficiency": None,
            "validator": {"checked": False, "result": "not_applicable"},
            "route": None,
            "evidence_count": 0,
            "error_type": None,
            "latency_ms": None,
        }
        try:
            answer = advisor.answer(
                case["question"],
                history=case.get("history", []),
                include_debug=True,
            )
        except Exception as exc:
            result.update(
                {
                    "status": "CHUA DO" if _is_rate_limited(exc) else "ERROR",
                    "error_type": type(exc).__name__,
                    "error_chain": _exception_chain(exc),
                    "retrieval_query": retrieval.last_query,
                    "retrieval": retrieval_delegate.last_diagnostics,
                    "translated_question": retrieval.translate_query(case["question"]),
                    "llm_called": generator.called,
                    "latency_ms": round((time.perf_counter() - started) * 1000, 3),
                }
            )
            return result
        evidence = from_vector_results(retrieval.last_results)
        translated = retrieval.translate_query(case["question"])
        retrieval_trace = retrieval_delegate.last_diagnostics or {}
        validator: dict[str, Any]
        if generator.called:
            try:
                validate_rag_answer(answer.answer, evidence)
                validator = {"checked": True, "valid": True, "error_type": None}
            except Exception as exc:
                validator = {
                    "checked": True,
                    "valid": False,
                    "error_type": type(exc).__name__,
                }
        else:
            validator = {"checked": False, "result": "no_generation"}
        result.update(
            {
                "translated_question": translated,
                "retrieval_query": retrieval.last_query,
                "retrieval": retrieval_trace,
                "sufficiency": _sufficiency_trace(
                    case["question"],
                    evidence,
                    translated_question=translated,
                    reason=answer.debug.sufficiency_reason if answer.debug else None,
                ),
                "validator": validator,
                "route": answer.route.value,
                "evidence_count": answer.evidence_count,
                "sources": [
                    {"document_id": source.document_id, "page": source.page_number}
                    for source in answer.sources
                ],
                "llm_called": generator.called,
            }
        )
        if translation_setup_error or retrieval_trace.get("translation_rate_limited"):
            result["status"] = "CHUA DO"
        result["latency_ms"] = round((time.perf_counter() - started) * 1000, 3)
        return result

    _run_with_checkpoint(
        selected,
        runner=run_case,
        existing_cases=existing_cases,
        output=output,
        output_path=args.output,
        resume=args.resume,
        pause_seconds=args.pause_seconds,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
