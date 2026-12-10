"""Phase 7: sequential real HTTP/TCP evaluation. No advisor calls or LLM judge."""

import argparse
import hashlib
import json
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
from app.schemas.chat import ChatResponse  # noqa: E402
from app.services.document.manifest import load_dataset_manifest  # noqa: E402
from app.services.evaluation.answers import load_answer_evaluation_dataset  # noqa: E402
from app.services.evaluation.e2e import build_source_oracle, calculate_e2e_metrics, evaluate_http_answer  # noqa: E402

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
    if status == 503:
        if detail == "Dữ liệu tra cứu đang tạm thời không khả dụng. Vui lòng thử lại sau.":
            return "retrieval"
        if detail == "Hệ thống AI đang tạm thời bận. Vui lòng thử lại sau.":
            return "provider"
        return "provider_or_retrieval"
    return "validator" if status == 502 else "api"


def submit_case(client: httpx.Client, origin: str, question: Any,
                oracle: list[dict[str, Any]], settings: Settings) -> dict[str, Any]:
    result = {
        **question.model_dump(mode="json"), "http_status": None, "request_id": None,
        "actual_route": None, "provider": None, "response_time_ms": None,
        "answer": None, "sources": [], "http_completed": False,
        "error_category": None, "overall_pass": False,
        "route_correct": False, "fact_coverage": 0.0, "matched_facts": [],
        "citation_valid": False, "citation_violations": [], "citation_references": [],
        "refused": False, "refusal_correct": False, "provider_correct": False,
        "unsupported_concrete_values": [], "hallucinated": False,
        "cleanliness_violations": [], "llm_called": False,
    }
    started = time.perf_counter()
    try:
        response = client.post(f"{origin}/api/chat", json={"message": question.question})
        result["latency_ms"] = round((time.perf_counter() - started) * 1000, 3)
        result["http_status"] = response.status_code
        result["request_id"] = request_id(response.headers.get("X-Request-ID"))
        try:
            payload = response.json()
        except ValueError:
            result["error_category"] = "contract"
            return result
        if response.status_code != 200:
            result["error_category"] = classify_http_error(response.status_code, payload.get("detail") if isinstance(payload, dict) else None)
            # Never save raw HTTP error/provider payloads or exception strings.
            return result
        parsed = ChatResponse.model_validate(payload)
        if not parsed.answer.strip():
            result["error_category"] = "contract"
            return result
        judged = evaluate_http_answer(question, parsed, oracle,
                                      latency_ms=result["latency_ms"], required_provider=settings.llm_provider)
        secret = settings.gemini_api_key.get_secret_value() if settings.gemini_api_key else None
        if not safe_public_content(parsed.model_dump(mode="json"), secret) or judged["cleanliness_violations"]:
            result["error_category"] = "unsafe_public_content_redacted"
            result["cleanliness_violations"] = ["unsafe_public_content_redacted"]
            return result
        result.update(judged)
        result.update(http_completed=True, answer=parsed.answer,
                      sources=[s.model_dump(mode="json") for s in parsed.sources],
                      provider=parsed.provider, response_time_ms=parsed.response_time_ms)
        # Header is part of the formal API boundary, even if answer checks pass.
        if result["request_id"] is None:
            result["overall_pass"] = False
            result["error_category"] = "contract"
    except httpx.HTTPError:
        result["error_category"] = "transport"
    except (ValidationError, ValueError, TypeError):
        result["error_category"] = "contract"
    result.setdefault("latency_ms", round((time.perf_counter() - started) * 1000, 3))
    return result


def run_evaluation(settings: Settings, dataset_path: Path, output_path: Path,
                   origin: str, *, timeout: float = 240,
                   case_ids: tuple[str, ...] = (), client: httpx.Client | None = None) -> dict[str, Any]:
    origin = validate_local_url(origin)
    if settings.llm_provider != "gemini" or settings.gemini_model != "gemini-3.1-flash-lite":
        raise ValueError("Formal Phase 7 requires explicitly configured Gemini 3.1 Flash Lite")
    if not settings.gemini_api_key or not settings.gemini_api_key.get_secret_value().strip():
        raise ValueError("Formal Phase 7 requires a backend Gemini key (not printed)")
    if output_path.exists():
        raise ValueError("Refusing to overwrite an evaluation artifact; choose a new --output")
    dataset = load_answer_evaluation_dataset(dataset_path)
    questions = [q for q in dataset.questions if not case_ids or q.id in case_ids]
    if not questions or (case_ids and set(case_ids) != {q.id for q in questions}):
        raise ValueError("Requested case IDs are absent from frozen dataset")
    manifest = load_dataset_manifest(settings.dataset_manifest_path)
    oracle = build_source_oracle(manifest)
    artifact: dict[str, Any] = {
        "schema_version": 1, "evaluation_name": dataset.name,
        "generated_at_utc": datetime.now(UTC).isoformat(), "transport": "real_HTTP_TCP",
        "formal_full_dataset": not case_ids, "dataset_sha256": hashlib.sha256(dataset_path.read_bytes()).hexdigest(),
        "configuration": {
            "api_origin": origin, "expected_provider": settings.llm_provider,
            "expected_model": settings.gemini_model, "client_timeout_seconds": timeout,
            "embedding_model": settings.embedding_model, "retrieval_top_k": settings.retrieval_top_k,
            "collection": settings.chroma_collection_name,
            "chunk_size": settings.chunk_size, "chunk_overlap": settings.chunk_overlap,
            "context_tokens": settings.max_context_tokens, "output_tokens": settings.llm_max_output_tokens,
            "source_sha256": {entry.document_id: hashlib.sha256(manifest.resolve_document_path(entry).read_bytes()).hexdigest()
                              for entry in manifest.manifest.documents},
            "manifest_sha256": hashlib.sha256(settings.dataset_manifest_path.read_bytes()).hexdigest(),
        },
        "limitations": [
            "HTTP response confirms provider, not model; model must be attested by backend launch/configuration.",
            "Local cited-page oracle is not the actual selected retrieval chunks; no debug endpoint introduced.",
            "Literal fact and value checks do not prove complete semantic faithfulness.",
        ], "cases": [],
    }
    owned_client = client is None
    session = client or httpx.Client(timeout=timeout, trust_env=False, follow_redirects=False)
    try:
        for question in questions:
            result = submit_case(session, origin, question, oracle, settings)
            artifact["cases"].append(result)
            artifact["metrics"] = calculate_e2e_metrics(artifact["cases"])
            # Incremental artifact retains completed cases if process is interrupted.
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(json.dumps(artifact, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            print(f"{question.id}: HTTP={result['http_status']} "
                  f"{'PASS' if result['overall_pass'] else 'FAIL'} category={result['error_category']} "
                  f"latency_ms={result['latency_ms']}", flush=True)
    finally:
        if owned_client:
            session.close()
    artifact["all_selected_cases_recorded"] = len(artifact["cases"]) == len(questions)
    output_path.write_text(json.dumps(artifact, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return artifact


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--api-origin", default="http://127.0.0.1:8000")
    parser.add_argument("--timeout", type=float, default=240)
    parser.add_argument("--case-id", action="append", default=[])
    args = parser.parse_args()
    if args.timeout <= 0:
        parser.error("timeout must be positive")
    try:
        artifact = run_evaluation(Settings(), args.dataset, args.output, args.api_origin,
                                  timeout=args.timeout, case_ids=tuple(args.case_id))
    except Exception:
        # Configuration/file errors can contain secrets; never print raw exception.
        print("FAIL: Evaluation setup unavailable; check provider, key presence, files and output path.", file=sys.stderr)
        return 2
    print(json.dumps(artifact["metrics"], ensure_ascii=False, indent=2))
    return 0 if all(r["overall_pass"] for r in artifact["cases"]) else 1


if __name__ == "__main__":
    raise SystemExit(main())
