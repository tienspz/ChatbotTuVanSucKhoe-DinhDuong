"""Phase 7: sequential real HTTP/TCP evaluation. No advisor calls or LLM judge."""

import argparse
import hashlib
import json
import math
import re
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit
from uuid import UUID

import httpx
from pydantic import ValidationError

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT / "backend"))

from app.core.config import Settings  # noqa: E402
from app.rag.config import (  # noqa: E402
    HYBRID_ENABLED,
    QUERY_EXPANSION_ENABLED,
    QUERY_TRANSLATION_ENABLED,
    RERANK_ENABLED,
    RERANKER_SCORE_THRESHOLD,
    RRF_K,
)
from app.services.retrieval.query_translation import (  # noqa: E402
    query_translation_configuration,
)
from app.schemas.chat import ChatResponse  # noqa: E402
from app.services.model_catalog import default_model_id  # noqa: E402
from app.services.evaluation.answers import (
    load_answer_evaluation_dataset,
    policy_refusal_texts,
)  # noqa: E402
from app.services.advice.policy import load_policy  # noqa: E402
from app.services.evaluation.e2e import (
    build_pdf_corpus_oracle,
    calculate_e2e_metrics,
    evaluate_http_answer,
)  # noqa: E402

DEFAULT_DATASET = PROJECT_ROOT / "eval/e2e_demo_questions.json"
DEFAULT_OUTPUT = PROJECT_ROOT / "artifacts/eval_results/phase7_e2e_results.json"
KEY_PATTERN = re.compile(r"AIza[A-Za-z0-9_-]{20,}")


def validate_local_url(value: str) -> str:
    parsed = urlsplit(value)
    if (parsed.scheme != "http" or parsed.hostname not in {"127.0.0.1", "localhost", "::1"}
            or parsed.username or parsed.password or parsed.query or parsed.fragment or parsed.path not in {"", "/"}):
        raise ValueError("E2E API URL must be a local HTTP origin")
    return value.rstrip("/")


def request_id(value: str | None) -> str | None:
    try:
        return str(UUID(value)) if value else None
    except ValueError:
        return None


def safe_public_content(payload: dict[str, Any], secret: str | None) -> bool:
    serialized = json.dumps(payload, ensure_ascii=False)
    return not ((secret and secret in serialized) or KEY_PATTERN.search(serialized))


def classify_http_error(status: int, detail: Any) -> str:
    if status in {429, 504}:
        return "provider"
    if detail == "Bước dịch truy vấn không hoàn tất; ca đánh giá chưa được đo.":
        return "translation_failed"
    if status == 503:
        if detail == "Dữ liệu tra cứu đang tạm thời không khả dụng. Vui lòng thử lại sau.":
            return "retrieval"
        if detail == "Hệ thống AI đang tạm thời bận. Vui lòng thử lại sau.":
            return "provider"
        return "provider_or_retrieval"
    return "validator" if status == 502 else "api"


def _retry_after_seconds(response: httpx.Response) -> float | None:
    """Read a numeric ``Retry-After`` header, if the server sent one."""
    raw = response.headers.get("Retry-After")
    if not raw:
        return None
    try:
        value = float(raw)
    except ValueError:
        return None
    return value if math.isfinite(value) and value >= 0 else None


def post_with_retry(
    client: httpx.Client,
    url: str,
    *,
    body: dict[str, Any],
    retries: int,
    base_seconds: float,
    max_seconds: float = 60.0,
) -> tuple[httpx.Response, int, float]:
    """POST, and retry only HTTP 429 with bounded exponential backoff.

    Returns the final response, the retry count and the total wait in ms.
    Other status codes are never retried, so a 500 is still reported as a
    failure instead of being hidden by repeats.
    """
    attempts = 0
    waited_seconds = 0.0
    response = client.post(url, json=body)
    while response.status_code == 429 and attempts < retries:
        attempts += 1
        delay = _retry_after_seconds(response)
        if delay is None:
            delay = base_seconds * (2 ** (attempts - 1))
        delay = min(max_seconds, delay)
        time.sleep(delay)
        waited_seconds += delay
        response = client.post(url, json=body)
    return response, attempts, waited_seconds * 1000


def seed_history(
    client: httpx.Client,
    origin: str,
    history: tuple[dict[str, str], ...],
    model_id: str,
    *,
    retries: int = 0,
    retry_base_seconds: float = 20.0,
) -> tuple[str | None, int, float, int | None]:
    """Ask the earlier turns so the API stores the conversation context.

    The chat endpoint reads history from the local conversation log, keyed by
    ``conversation_id``, so a follow-up question needs its earlier turns to
    exist in that log first. Returns the conversation id, or ``None`` when the
    turns could not be stored.
    """
    conversation_id: str | None = None
    retry_count = 0
    retry_wait_ms = 0.0
    for turn in history:
        if turn.get("role") != "user" or not (turn.get("content") or "").strip():
            return None, retry_count, retry_wait_ms, None
        body: dict[str, Any] = {
            "message": turn["content"],
            "model_id": model_id,
        }
        if conversation_id is not None:
            body["conversation_id"] = conversation_id
        response, retries_used, waited_ms = post_with_retry(
            client,
            f"{origin}/api/chat",
            body=body,
            retries=retries,
            base_seconds=retry_base_seconds,
        )
        retry_count += retries_used
        retry_wait_ms += waited_ms
        if response.status_code != 200:
            return None, retry_count, retry_wait_ms, response.status_code
        payload = response.json()
        conversation_id = payload.get("conversation_id") if isinstance(payload, dict) else None
        if not isinstance(conversation_id, str) or not conversation_id:
            return None, retry_count, retry_wait_ms, response.status_code
    return conversation_id, retry_count, retry_wait_ms, None


def _validate_e2e_checkpoint(
    checkpoint: dict[str, Any],
    *,
    dataset_sha256: str,
    configuration: dict[str, Any],
    selected_case_ids: list[str],
) -> dict[str, dict[str, Any]]:
    if checkpoint.get("dataset_sha256") != dataset_sha256:
        raise ValueError("Cannot resume: dataset hash differs from checkpoint.")
    if checkpoint.get("selected_case_ids") != selected_case_ids:
        raise ValueError("Cannot resume: selected case IDs differ from checkpoint.")
    previous_configuration = checkpoint.get("configuration")
    if not isinstance(previous_configuration, dict):
        raise ValueError("Cannot resume: checkpoint configuration is missing.")
    for key in configuration:
        if previous_configuration.get(key) != configuration[key]:
            raise ValueError(f"Cannot resume: {key} differs from checkpoint.")
    previous_cases = checkpoint.get("cases")
    if not isinstance(previous_cases, list):
        raise ValueError("Cannot resume: checkpoint cases are missing.")
    selected = set(selected_case_ids)
    existing: dict[str, dict[str, Any]] = {}
    for case in previous_cases:
        if not isinstance(case, dict) or case.get("id") not in selected:
            raise ValueError("Cannot resume: checkpoint contains an unknown case.")
        if case["id"] in existing:
            raise ValueError("Cannot resume: checkpoint contains duplicate cases.")
        existing[case["id"]] = case
    return existing


def _write_e2e_checkpoint(path: Path, artifact: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = path.with_suffix(path.suffix + ".tmp")
    temporary_path.write_text(
        json.dumps(artifact, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    temporary_path.replace(path)


def submit_case(client: httpx.Client, origin: str, question: Any,
                oracle: list[dict[str, Any]], settings: Settings,
                refusal_messages: tuple[str, ...] = (),
                retries: int = 0, retry_base_seconds: float = 20.0) -> dict[str, Any]:
    requested_model_id = default_model_id(settings)
    requested_provider, separator, requested_model = requested_model_id.partition(":")
    if not separator:
        requested_provider = settings.llm_provider
        requested_model = requested_model_id
    result = {
        "retry_count": 0, "retry_wait_ms": 0.0,
        **question.model_dump(mode="json"), "http_status": None, "request_id": None,
        "actual_route": None, "provider": None, "model": None,
        "provider_attested": False, "model_attested": False,
        "generation_called": False,
        "response_time_ms": None,
        "answer": None, "sources": [], "http_completed": False,
        "error_category": None, "overall_pass": False,
        "translation_failed": False, "measurement_status": "MEASURED",
        "route_correct": False, "fact_coverage": 0.0, "matched_facts": [],
        "citation_valid": False, "citation_contract_valid": False,
        "citation_has_reference": False, "citation_document_match": None,
        "citation_page_match": None, "refusal_with_source": False,
        "citation_violations": [], "citation_references": [],
        "refused": False, "refusal_correct": False, "provider_correct": False,
        "unsupported_concrete_values": [], "hallucinated": False,
        "cleanliness_violations": [], "llm_called": False,
        "history_turns_sent": 0,
        "requested_model_id": requested_model_id,
        "requested_provider": requested_provider,
        "requested_model": requested_model,
    }
    started = time.perf_counter()

    def _elapsed() -> float:
        return round((time.perf_counter() - started) * 1000, 3)

    # Every return path must carry latency_ms, because metrics read it for all cases.
    result["latency_ms"] = 0.0
    try:
        model_id = result["requested_model_id"]
        body: dict[str, Any] = {
            "message": question.question,
            "model_id": model_id,
        }
        if question.history:
            (
                conversation_id,
                history_retries,
                history_wait_ms,
                history_status,
            ) = seed_history(
                client,
                origin,
                question.history,
                model_id,
                retries=retries,
                retry_base_seconds=retry_base_seconds,
            )
            result["retry_count"] += history_retries
            result["retry_wait_ms"] += history_wait_ms
            if conversation_id is None:
                result["http_status"] = history_status
                result["error_category"] = (
                    classify_http_error(history_status, None)
                    if history_status is not None and history_status >= 400
                    else "contract"
                )
                if result["error_category"] in {"provider", "translation_failed"}:
                    result["measurement_status"] = "CHƯA ĐO"
                result["latency_ms"] = _elapsed()
                return result
            body["conversation_id"] = conversation_id
            result["history_turns_sent"] = len(question.history)
        response, retry_count, retry_wait_ms = post_with_retry(
            client, f"{origin}/api/chat", body=body,
            retries=retries, base_seconds=retry_base_seconds,
        )
        result["retry_count"] += retry_count
        result["retry_wait_ms"] = round(
            result["retry_wait_ms"] + retry_wait_ms, 3
        )
        result["latency_ms"] = round((time.perf_counter() - started) * 1000, 3)
        result["http_status"] = response.status_code
        result["request_id"] = request_id(response.headers.get("X-Request-ID"))
        try:
            payload = response.json()
        except ValueError:
            result["error_category"] = "contract"
            result["latency_ms"] = _elapsed()
            return result
        if response.status_code != 200:
            result["error_category"] = classify_http_error(response.status_code, payload.get("detail") if isinstance(payload, dict) else None)
            if result["error_category"] == "translation_failed":
                result["translation_failed"] = True
                result["measurement_status"] = "CHƯA ĐO"
            elif result["error_category"] == "provider":
                result["measurement_status"] = "CHƯA ĐO"
            # Never save raw HTTP error/provider payloads or exception strings.
            result["latency_ms"] = _elapsed()
            return result
        parsed = ChatResponse.model_validate(payload)
        if not parsed.answer.strip():
            result["error_category"] = "contract"
            result["latency_ms"] = _elapsed()
            return result
        judged = evaluate_http_answer(question, parsed, oracle,
                                      latency_ms=result["latency_ms"], required_provider=settings.llm_provider,
                                      refusal_messages=refusal_messages)
        secret = settings.gemini_api_key.get_secret_value() if settings.gemini_api_key else None
        if not safe_public_content(parsed.model_dump(mode="json"), secret) or judged["cleanliness_violations"]:
            result["error_category"] = "unsafe_public_content_redacted"
            result["cleanliness_violations"] = ["unsafe_public_content_redacted"]
            result["latency_ms"] = _elapsed()
            return result
        result.update(judged)
        result.update(http_completed=True, answer=parsed.answer,
                      sources=[s.model_dump(mode="json") for s in parsed.sources],
                      provider=parsed.provider, model=parsed.model,
                      provider_attested=parsed.provider is not None,
                      model_attested=bool(parsed.model),
                      generation_called=parsed.generation_called,
                      provider_model_attestation={
                          "selection_source": "explicit_request_model_id",
                          "requested_provider": requested_provider,
                          "requested_model": requested_model,
                          "response_provider": parsed.provider,
                          "response_model": parsed.model,
                          "generation_provider_attested": (
                              parsed.provider is not None and parsed.generation_called
                          ),
                          "generation_model_attested": (
                              bool(parsed.model) and parsed.generation_called
                          ),
                      },
                      response_time_ms=parsed.response_time_ms)
        # Header is part of the formal API boundary, even if answer checks pass.
        if result["request_id"] is None:
            result["overall_pass"] = False
            result["error_category"] = "contract"
    except httpx.HTTPError:
        result["error_category"] = "transport"
    except (ValidationError, ValueError, TypeError):
        result["error_category"] = "contract"
    result["latency_ms"] = _elapsed()
    return result


def run_evaluation(settings: Settings, dataset_path: Path, output_path: Path,
                   origin: str, *, timeout: float = 240,
                   case_ids: tuple[str, ...] = (), client: httpx.Client | None = None,
                   retry_429: int = 0,
                   retry_base_seconds: float = 20.0,
                   pause_seconds: float = 0.0,
                   resume: bool = False) -> dict[str, Any]:
    origin = validate_local_url(origin)
    if not settings.rag_evaluation_mode:
        raise ValueError("RAG_EVALUATION_MODE must be true for strict E2E measurements")
    if settings.llm_provider == "gemini" and (
        not settings.gemini_api_key
        or not settings.gemini_api_key.get_secret_value().strip()
    ):
        raise ValueError("Gemini provider requires a backend key (not printed)")
    if output_path.exists() and not resume:
        raise ValueError("Refusing to overwrite an evaluation artifact; choose a new --output")
    dataset = load_answer_evaluation_dataset(dataset_path)
    questions = [q for q in dataset.questions if not case_ids or q.id in case_ids]
    if not questions or (case_ids and set(case_ids) != {q.id for q in questions}):
        raise ValueError("Requested case IDs are absent from frozen dataset")
    dataset_sha256 = hashlib.sha256(dataset_path.read_bytes()).hexdigest()
    selected_case_ids = [question.id for question in questions]
    chunks_path = PROJECT_ROOT / "artifacts/vector_store/processed/chunks.jsonl"
    oracle = build_pdf_corpus_oracle(chunks_path)
    # Out-of-scope questions are answered with the policy's ``mau_tu_choi``;
    # that text is a refusal and must be scored as one.
    refusal_messages = policy_refusal_texts(
        load_policy(settings.advice_policy_path)
    )
    artifact: dict[str, Any] = {
        "schema_version": 1, "evaluation_name": dataset.name,
        "generated_at_utc": datetime.now(UTC).isoformat(), "transport": "real_HTTP_TCP",
        "formal_full_dataset": not case_ids, "dataset_sha256": dataset_sha256,
        "selected_case_ids": selected_case_ids,
        "configuration": {
            "api_origin": origin, "expected_provider": settings.llm_provider,
            "requested_model_id": default_model_id(settings),
            "expected_model": settings.gemini_model if settings.llm_provider == "gemini" else settings.llm_model, "client_timeout_seconds": timeout,
            "query_translation": query_translation_configuration(settings),
            "evaluation_strict_translation": settings.rag_evaluation_mode,
            "runtime_flags": {
                "hybrid": HYBRID_ENABLED,
                "translation": QUERY_TRANSLATION_ENABLED,
                "query_expansion": QUERY_EXPANSION_ENABLED,
                "reranker": RERANK_ENABLED,
                "reranker_score_threshold": RERANKER_SCORE_THRESHOLD,
                "rrf_k": RRF_K,
            },
            "embedding_model": settings.rag_embedding_model, "retrieval_top_k": settings.rag_top_k,
            "collection": settings.rag_collection_name,
            "context_tokens": settings.max_context_tokens, "output_tokens": settings.llm_max_output_tokens,
            "retry_429_attempts": retry_429, "retry_429_base_seconds": retry_base_seconds,
            "oracle_sha256": hashlib.sha256(chunks_path.read_bytes()).hexdigest(),
        },
        "limitations": [
            "HTTP response confirms provider, not model; model must be attested by backend launch/configuration.",
            "Local cited-page oracle is not the actual selected retrieval chunks; no debug endpoint introduced.",
            "Literal fact and value checks do not prove complete semantic faithfulness.",
        ], "cases": [],
    }
    existing_by_id: dict[str, dict[str, Any]] = {}
    if output_path.exists():
        try:
            checkpoint = json.loads(output_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ValueError("Cannot resume: checkpoint is unreadable.") from exc
        existing_by_id = _validate_e2e_checkpoint(
            checkpoint,
            dataset_sha256=dataset_sha256,
            configuration=artifact["configuration"],
            selected_case_ids=selected_case_ids,
        )
        artifact["cases"] = list(existing_by_id.values())
    owned_client = client is None
    session = client or httpx.Client(timeout=timeout, trust_env=False, follow_redirects=False)
    try:
        for index, question in enumerate(questions, start=1):
            previous = existing_by_id.get(question.id)
            if resume and previous is not None and previous.get("measurement_status") != "CHƯA ĐO":
                print(f"{question.id}: already measured", flush=True)
                continue
            result = submit_case(
                session, origin, question, oracle, settings, refusal_messages,
                retries=retry_429, retry_base_seconds=retry_base_seconds,
            )
            existing_by_id[question.id] = result
            artifact["cases"] = [
                existing_by_id[item.id]
                for item in questions
                if item.id in existing_by_id
            ]
            artifact["metrics"] = calculate_e2e_metrics(artifact["cases"])
            artifact["measurement_summary"] = {
                "case_count": len(artifact["cases"]),
                "translation_failed_count": sum(
                    case["translation_failed"] for case in artifact["cases"]
                ),
                "measurement_status_counts": {
                    status: sum(
                        case["measurement_status"] == status
                        for case in artifact["cases"]
                    )
                    for status in ("MEASURED", "CHƯA ĐO")
                },
            }
            _write_e2e_checkpoint(output_path, artifact)
            print(f"{question.id}: HTTP={result['http_status']} "
                  f"{'PASS' if result['overall_pass'] else 'FAIL'} category={result['error_category']} "
                  f"latency_ms={result['latency_ms']}", flush=True)
            if pause_seconds > 0 and index < len(questions):
                time.sleep(pause_seconds)
    finally:
        if owned_client:
            session.close()
    artifact["cases"] = [
        existing_by_id[item.id]
        for item in questions
        if item.id in existing_by_id
    ]
    artifact["all_selected_cases_recorded"] = len(artifact["cases"]) == len(questions)
    providers = sorted({case["provider"] for case in artifact["cases"] if case.get("provider")})
    models = sorted({case["model"] for case in artifact["cases"] if case.get("model")})
    artifact["provider_attestation"] = {
        "expected_provider": settings.llm_provider,
        "observed_providers": providers,
        "observed_models": models,
        "provider_attested_case_count": sum(bool(case.get("provider_attested")) for case in artifact["cases"]),
        "model_attested_case_count": sum(bool(case.get("model_attested")) for case in artifact["cases"]),
        "provider_mismatch_count": sum(
            bool(case.get("provider_attested") and case.get("provider") != settings.llm_provider)
            for case in artifact["cases"]
        ),
    }
    if artifact["cases"]:
        artifact["metrics"] = calculate_e2e_metrics(artifact["cases"])
        artifact["measurement_summary"] = {
            "case_count": len(artifact["cases"]),
            "translation_failed_count": sum(
                case["translation_failed"] for case in artifact["cases"]
            ),
            "measurement_status_counts": {
                status: sum(
                    case["measurement_status"] == status
                    for case in artifact["cases"]
                )
                for status in ("MEASURED", "CHƯA ĐO")
            },
        }
    _write_e2e_checkpoint(output_path, artifact)
    return artifact


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--api-origin", default="http://127.0.0.1:8000")
    parser.add_argument("--timeout", type=float, default=240)
    parser.add_argument("--case-id", action="append", default=[])
    parser.add_argument("--retry-429", type=int, default=2,
                        help="bounded retries for HTTP 429 (default 2)")
    parser.add_argument("--retry-base-seconds", type=float, default=20.0,
                        help="base wait for exponential 429 backoff")
    parser.add_argument("--pause-seconds", type=float, default=0.0,
                        help="wait between cases to reduce provider rate limiting")
    parser.add_argument("--resume", action="store_true",
                        help="resume from the output checkpoint and retry unmeasured cases")
    args = parser.parse_args()
    if args.timeout <= 0:
        parser.error("timeout must be positive")
    if args.retry_429 < 0 or args.retry_base_seconds <= 0 or args.pause_seconds < 0:
        parser.error("retry settings must be non-negative and positive")
    try:
        artifact = run_evaluation(Settings(), args.dataset, args.output, args.api_origin,
                                  timeout=args.timeout, case_ids=tuple(args.case_id),
                                  retry_429=args.retry_429,
                                  retry_base_seconds=args.retry_base_seconds,
                                  pause_seconds=args.pause_seconds,
                                  resume=args.resume)
    except Exception:
        # Configuration/file errors can contain secrets; never print raw exception.
        print("FAIL: Evaluation setup unavailable; check provider, key presence, files and output path.", file=sys.stderr)
        return 2
    print(json.dumps(artifact["metrics"], ensure_ascii=False, indent=2))
    return 0 if all(r["overall_pass"] for r in artifact["cases"]) else 1


if __name__ == "__main__":
    raise SystemExit(main())
