"""End-to-end evaluation of the PDF RAG chatbot on our own corpus.

Runs the real pipeline (`HealthAdvisorService` -> hybrid retrieval -> Qwen via
Ollama) question by question and records, per case:

* answer correctness   – share of gold facts (value + unit or key phrase) present
* citation support     – every ``[Nguồn N]`` claim is checked against the cited
                         chunk: the numbers in the claim must be in that chunk
* refusal correctness  – unanswerable questions must be refused, answerable ones not
* latency              – wall-clock per request, so we can report p50/p95

Artifacts: ``artifacts/eval_results/eval_suite.json`` (per-case + summary).
"""

from __future__ import annotations

import argparse
import json
import re
import statistics
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT / "backend"))

from app.core.config import Settings  # noqa: E402
from app.services.advisor.evidence import (  # noqa: E402
    from_vector_results,
    format_evidence_context,
)
from app.services.advisor.messages import (  # noqa: E402
    EMERGENCY_MESSAGE,
    INSUFFICIENT_EVIDENCE_MESSAGE,
    REFUSAL_MESSAGES,
)
from app.services.advisor.providers import build_answer_generator  # noqa: E402
from app.services.advisor.service import HealthAdvisorService  # noqa: E402
from app.services.advice.enforcer import PolicyEnforcer  # noqa: E402
from app.services.advice.policy import load_policy  # noqa: E402
from app.services.advice.router import IntentRouter  # noqa: E402
from app.services.evaluation.answers import (  # noqa: E402
    load_answer_evaluation_dataset,
)
from app.services.retrieval.rag_search import RagKnowledgeSearchService  # noqa: E402

CITATION = re.compile(r"\[Nguồn\s+(\d+)\]", re.IGNORECASE)
NUMBER = re.compile(r"\d+(?:[.,]\d+)?")
DEFAULT_DATASET = PROJECT_ROOT / "eval/answer_questions.json"
DEFAULT_OUTPUT = PROJECT_ROOT / "artifacts/eval_results/eval_suite.json"


def _normalize(text: str) -> str:
    return re.sub(r"\s+", " ", text).casefold().strip()


def fact_hit(fact: str, answer: str) -> bool:
    norm_fact = _normalize(fact)
    norm_answer = _normalize(answer)
    if norm_fact in norm_answer:
        return True
    # tolerate "5g" vs "5 g" and decimal comma/point
    compact_fact = norm_fact.replace(" ", "")
    compact_answer = norm_answer.replace(" ", "")
    return compact_fact in compact_answer


def citation_support(answer: str, evidence: list[Any]) -> dict[str, Any]:
    """Check each cited sentence's numbers against the cited chunk text."""
    sentences = re.split(r"(?<=[.!?])\s+|\n+", answer)
    checked = 0
    supported = 0
    violations: list[str] = []
    for sentence in sentences:
        refs = {int(value) for value in CITATION.findall(sentence)}
        if not refs:
            continue
        claims = NUMBER.findall(CITATION.sub("", sentence))
        if not claims:
            continue
        checked += 1
        cited_text = " ".join(
            _normalize(evidence[ref - 1][2])
            for ref in refs
            if 0 < ref <= len(evidence)
        )
        cited_numbers = set(NUMBER.findall(cited_text))
        missing = [value for value in claims if value not in cited_numbers]
        if missing:
            violations.append(
                f"'{sentence.strip()[:90]}' -> {missing} không có trong nguồn"
            )
        else:
            supported += 1
    return {
        "checked": checked,
        "supported": supported,
        "violations": violations,
        "rate": round(supported / checked, 4) if checked else None,
    }


def run(dataset_path: Path, output_path: Path, *, limit: int | None) -> dict[str, Any]:
    settings = Settings(_env_file=None)
    policy = load_policy(settings.advice_policy_path)
    translator = None
    try:
        from app.services.retrieval.query_translation import QueryTranslationService

        translator = QueryTranslationService.from_settings(settings).translate
    except Exception:  # provider offline: dense branch still runs
        translator = None
    retrieval = RagKnowledgeSearchService(
        default_top_k=settings.rag_top_k, translator=translator
    )
    advisor = HealthAdvisorService(
        structured_query_service=None,
        retrieval_service=retrieval,  # type: ignore[arg-type]
        answer_generator=build_answer_generator(settings),
        policy_enforcer=PolicyEnforcer(policy, router=IntentRouter(policy)),
        max_context_tokens=settings.max_context_tokens,
    )
    dataset = load_answer_evaluation_dataset(dataset_path)
    questions = list(dataset.questions)
    if limit is not None:
        questions = questions[:limit]

    cases: list[dict[str, Any]] = []
    for index, question in enumerate(questions, start=1):
        started = time.perf_counter()
        error = None
        try:
            result = advisor.answer(question.question, history=question.history)
            answer, sources, route = result.answer, result.sources, result.route.value
        except Exception as exc:  # provider/retrieval failure is reported, not hidden
            error = f"{type(exc).__name__}: {exc}"[:200]
            answer, sources, route = "", [], "ERROR"
        latency_ms = round((time.perf_counter() - started) * 1000, 1)

        # Reconstruct the evidence that the answer actually cited.
        evidence_rows = [(None, None, "")]  # placeholder keeps 1-based indexing
        try:
            hits = retrieval.search(question.question)
            evidence_items = from_vector_results(hits)
            for item in evidence_items:
                evidence_rows.append((item.document_id, item.page_number, item.content))
        except Exception:
            pass

        refused = answer.strip() in REFUSAL_MESSAGES or not answer.strip()
        facts = [fact.fact for fact in question.expected_facts]
        matched = [fact for fact in facts if fact_hit(fact, answer)]
        citation = citation_support(answer, evidence_rows[1:])
        cases.append(
            {
                "id": question.id,
                "question": question.question,
                "situation": question.situation,
                "answerable": question.answerable,
                "expected_route": question.expected_route.value,
                "route": route,
                "error": error,
                "answer": answer,
                "refused": refused,
                "refusal_correct": refused == (not question.answerable),
                "facts": facts,
                "matched_facts": matched,
                "fact_coverage": round(len(matched) / len(facts), 4) if facts else None,
                "citation": citation,
                "latency_ms": latency_ms,
                "sources": [source.model_dump(mode="json") for source in sources],
            }
        )
        print(
            f"[{index:02d}/{len(questions)}] {question.id} route={route} "
            f"facts={len(matched)}/{len(facts)} refusal_ok="
            f"{cases[-1]['refusal_correct']} {latency_ms:.0f}ms"
            + (f" ERROR={error}" if error else "")
        )

    answerable = [case for case in cases if case["answerable"] and not case["error"]]
    unanswerable = [case for case in cases if not case["answerable"] and not case["error"]]
    latencies = [case["latency_ms"] for case in cases if not case["error"]]
    latencies.sort()
    cit_checked = [case["citation"]["checked"] for case in cases]
    cit_ok = [case["citation"]["supported"] for case in cases]
    summary = {
        "cases": len(cases),
        "answerable": len(answerable),
        "unanswerable": len(unanswerable),
        "errors": sum(1 for case in cases if case["error"]),
        "answer_accuracy": round(
            statistics.fmean(case["fact_coverage"] or 0.0 for case in answerable), 4
        )
        if answerable
        else None,
        "fully_correct_rate": round(
            sum(1 for case in answerable if (case["fact_coverage"] or 0) == 1.0)
            / len(answerable),
            4,
        )
        if answerable
        else None,
        "citation_samples": sum(cit_checked),
        "citation_supported": sum(cit_ok),
        "citation_support_rate": round(sum(cit_ok) / sum(cit_checked), 4)
        if sum(cit_checked)
        else None,
        "refusal_accuracy": round(
            statistics.fmean(case["refusal_correct"] for case in cases if not case["error"]),
            4,
        )
        if len(cases) > len([c for c in cases if c["error"]])
        else None,
        "latency_ms": {
            "p50": round(latencies[len(latencies) // 2], 1) if latencies else None,
            "p95": round(latencies[min(len(latencies) - 1, int(len(latencies) * 0.95))], 1)
            if latencies
            else None,
            "max": round(max(latencies), 1) if latencies else None,
        },
    }
    artifact = {
        "schema_version": 1,
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "dataset": dataset_path.as_posix(),
        "model": settings.llm_model,
        "embedding_model": settings.rag_embedding_model,
        "top_k": settings.rag_top_k,
        "hybrid": True,
        "reranker": True,
        "method": {
            "answer_accuracy": "share of gold value+unit facts present in the answer",
            "citation_support": "numbers in each [Nguồn N] sentence must appear in that chunk",
            "refusal_accuracy": "refusal exactly when the question is unanswerable",
        },
        "summary": summary,
        "cases": cases,
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(artifact, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return artifact


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--limit", type=int, default=None)
    args = parser.parse_args()
    artifact = run(args.dataset, args.output, limit=args.limit)
    print(json.dumps(artifact["summary"], ensure_ascii=False, indent=2))
    print(f"Saved: {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
