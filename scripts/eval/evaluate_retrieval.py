"""Evaluate the active ``app.rag`` retrieval pipeline (E5 + health_nutrition_kb).

The evaluation never calls a generation model, never re-indexes and never runs
an LLM judge: relevance is judged deterministically against the declared
``doc_id``, page range and expected evidence phrases of each dataset entry.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[2]
BACKEND_ROOT = PROJECT_ROOT / "backend"
sys.path.insert(0, str(BACKEND_ROOT))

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
    TOP_K,
)
from app.rag.vectorstore import collection_count  # noqa: E402
from app.services.advisor.retrieval_query import build_retrieval_query  # noqa: E402
from app.services.evaluation.retrieval import (  # noqa: E402
    evaluate_ranked_results,
    judge_result,
    load_retrieval_evaluation_dataset,
)
from app.services.retrieval.rag_search import RagKnowledgeSearchService  # noqa: E402
from app.services.retrieval.rag_search import QueryTranslationFailedError  # noqa: E402
from app.services.retrieval.query_translation import (  # noqa: E402
    query_translation_configuration,
)

DEFAULT_RESULTS_PATH = PROJECT_ROOT / "artifacts/eval_results/retrieval_eval.json"


def build_retrieval_service(
    top_k: int, *, fail_on_translation_error: bool = True
) -> RagKnowledgeSearchService:
    """Build the same service the chat runtime uses (translation included)."""
    translator = None
    try:
        from app.core.config import Settings
        from app.services.retrieval.query_translation import QueryTranslationService

        translator = QueryTranslationService.from_settings(
            Settings(_env_file=None)
        ).translate
    except Exception:  # provider offline: dense branch still runs
        translator = None
    return RagKnowledgeSearchService(
        default_top_k=top_k,
        persist_directory=CHROMA_DIR,
        collection_name=COLLECTION_NAME,
        translator=translator,
        diagnostics_enabled=True,
        fail_on_translation_error=fail_on_translation_error,
    )


def run_evaluation(
    dataset_path: Path,
    output_path: Path,
    *,
    top_k: int = TOP_K,
    limit: int | None = None,
) -> dict[str, Any]:
    """Run the active retriever over a dataset split and persist auditable JSON."""
    settings = Settings(_env_file=None)
    dataset = load_retrieval_evaluation_dataset(dataset_path)
    questions = dataset.questions if limit is None else dataset.questions[:limit]
    indexed = collection_count(
        persist_directory=CHROMA_DIR, collection_name=COLLECTION_NAME
    )
    if indexed == 0:
        raise RuntimeError(
            f"Chroma collection '{COLLECTION_NAME}' is empty; run `python -m app.rag.ingest` first"
        )
    retrieval = build_retrieval_service(top_k)

    evaluated_questions: list[dict[str, Any]] = []
    for index, question in enumerate(questions, start=1):
        started = time.perf_counter()
        # Mirror the runtime: follow-ups are rewritten with the user's history
        # before semantic retrieval, independent questions stay unchanged.
        retrieval_query = build_retrieval_query(question.question, question.history)
        translation_failed = False
        translation_failure_type: str | None = None
        try:
            results = retrieval.search(retrieval_query.query)
        except QueryTranslationFailedError as exc:
            results = ()
            translation_failed = True
            translation_failure_type = str(exc)
        latency_ms = round((time.perf_counter() - started) * 1000, 3)
        ranked_results = []
        for rank, result in enumerate(results, start=1):
            judgment = judge_result(question, result)
            ranked_results.append(
                {
                    "rank": rank,
                    "chunk_id": result.chunk_id,
                    "document": result.metadata.get("document_id"),
                    "document_name": result.metadata.get("document_name"),
                    "page": result.metadata.get("page_number"),
                    "relevance_score": round(result.relevance_score, 8),
                    "text": result.text[:400],
                    **judgment,
                }
            )
        evaluated_questions.append(
            {
                **question.model_dump(mode="json"),
                "retrieval_query": retrieval_query.query,
                "retrieval_query_rewritten": retrieval_query.rewritten,
                "retrieval_query_reason": retrieval_query.reason,
                "translation_failed": translation_failed,
                "translation_failure_type": translation_failure_type,
                "measurement_status": "CHƯA ĐO" if translation_failed else "MEASURED",
                "translation_diagnostics": retrieval.last_diagnostics,
                "latency_ms": latency_ms,
                "results": ranked_results,
            }
        )
        print(f"[{index:02d}/{len(questions)}] {question.id}")

    metrics = evaluate_ranked_results(evaluated_questions)
    artifact = {
        "schema_version": 2,
        "split": dataset.split,
        "evaluation_name": dataset.name,
        "dataset_path": dataset_path.as_posix(),
        "dataset_sha256": hashlib.sha256(dataset_path.read_bytes()).hexdigest(),
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "configuration": {
            "pipeline": "app.rag (PyMuPDF -> E5 -> ChromaDB)",
            "embedding_model": EMBED_MODEL,
            "collection_name": COLLECTION_NAME,
            "chroma_dir": CHROMA_DIR.as_posix(),
            "retrieval_top_k": top_k,
            "indexed_chunk_count": indexed,
            "query_translation": query_translation_configuration(settings),
            "evaluation_strict_translation": True,
            "answer_provider_context": settings.llm_provider,
            "runtime_flags": {
                "hybrid": HYBRID_ENABLED,
                "translation": QUERY_TRANSLATION_ENABLED,
                "query_expansion": QUERY_EXPANSION_ENABLED,
                "reranker": RERANK_ENABLED,
                "reranker_score_threshold": RERANKER_SCORE_THRESHOLD,
            },
        },
        "relevance_definition": {
            "answerable": (
                "Relevant when doc_id matches (or an accepted alternate document) "
                "and at least one expected evidence phrase appears in the chunk "
                "after Unicode/case/whitespace normalization."
            ),
            "unanswerable": "No chunk is ever marked relevant; refusals are scored separately.",
            "metric_scope": "Recall@K, MRR and nDCG@K use answerable questions only.",
        },
        "metrics": metrics,
        "measurement_summary": {
            "case_count": len(evaluated_questions),
            "translation_failed_count": sum(
                item["translation_failed"] for item in evaluated_questions
            ),
            "measurement_status_counts": {
                status: sum(
                    item["measurement_status"] == status
                    for item in evaluated_questions
                )
                for status in ("MEASURED", "CHƯA ĐO")
            },
        },
        "questions": evaluated_questions,
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(artifact, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return artifact


def main() -> int:
    settings = Settings(_env_file=None)
    parser = argparse.ArgumentParser(
        description="Evaluate the active PDF retrieval pipeline without an LLM judge."
    )
    parser.add_argument("--dataset", type=Path, default=settings.evaluation_dataset_path)
    parser.add_argument("--output", type=Path, default=DEFAULT_RESULTS_PATH)
    parser.add_argument("--top-k", type=int, default=TOP_K)
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Only evaluate the first N questions (dry-run).",
    )
    arguments = parser.parse_args()
    artifact = run_evaluation(
        arguments.dataset,
        arguments.output,
        top_k=arguments.top_k,
        limit=arguments.limit,
    )
    print(json.dumps(artifact["metrics"], ensure_ascii=False, indent=2))
    print(f"Saved: {arguments.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
