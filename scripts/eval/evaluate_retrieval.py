"""Run the formal baseline retrieval evaluation against local Ollama and Chroma."""

import argparse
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
from app.services.embedding.ollama import OllamaEmbeddingService  # noqa: E402
from app.services.evaluation.retrieval import (  # noqa: E402
    evaluate_ranked_results,
    judge_result,
    load_retrieval_evaluation_dataset,
)
from app.services.retrieval.service import SimilaritySearchService  # noqa: E402
from app.services.vector_store.chroma_store import ChromaVectorStore  # noqa: E402


DEFAULT_RESULTS_PATH = PROJECT_ROOT / "artifacts/eval_results/baseline_retrieval_results.json"


def run_evaluation(dataset_path: Path, output_path: Path) -> dict[str, Any]:
    """Execute the current configured retriever and persist auditable JSON results."""
    settings = Settings()
    dataset = load_retrieval_evaluation_dataset(dataset_path)
    embedding_service = OllamaEmbeddingService.from_settings(settings)
    embedding_service.validate_local_model()
    vector_store = ChromaVectorStore.from_settings(settings)
    if vector_store.count() == 0:
        raise RuntimeError("The configured Chroma collection is empty")
    retrieval_service = SimilaritySearchService(
        embedding_service=embedding_service,
        vector_store=vector_store,
        default_top_k=settings.retrieval_top_k,
    )

    evaluated_questions: list[dict[str, Any]] = []
    for index, question in enumerate(dataset.questions, start=1):
        started = time.perf_counter()
        results = retrieval_service.search(question.question)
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
                    "section": result.metadata.get("section"),
                    "distance": round(result.distance, 8),
                    "relevance_score": round(result.relevance_score, 8),
                    "text": result.text,
                    **judgment,
                }
            )
        evaluated_questions.append(
            {
                **question.model_dump(mode="json"),
                "latency_ms": latency_ms,
                "results": ranked_results,
            }
        )
        print(f"[{index:02d}/{len(dataset.questions)}] {question.id}")

    metrics = evaluate_ranked_results(evaluated_questions)
    artifact = {
        "schema_version": 1,
        "evaluation_name": dataset.name,
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "configuration": {
            "embedding_provider": settings.embedding_provider,
            "embedding_model": settings.embedding_model,
            "vector_db": settings.vector_db,
            "distance_metric": "cosine",
            "retrieval_top_k": settings.retrieval_top_k,
            "chunk_size": settings.chunk_size,
            "chunk_overlap": settings.chunk_overlap,
            "similarity_threshold": settings.retrieval_score_threshold,
            "collection_name": settings.chroma_collection_name,
            "indexed_chunk_count": vector_store.count(),
        },
        "relevance_definition": {
            "answerable": (
                "A chunk is relevant when document_id matches, expected_page matches "
                "when specified, and the chunk contains at least one literal expected "
                "evidence phrase after Unicode/case/whitespace normalization."
            ),
            "unanswerable": (
                "No returned chunk is marked relevant; top results are retained for "
                "manual misleading-context and hallucination-risk analysis."
            ),
            "metric_scope": "Hit@K and MRR use answerable questions only.",
            "fact_recall": (
                "Fraction of expected evidence phrases found in correctly sourced "
                "chunks within K."
            ),
        },
        "metrics": metrics,
        "questions": evaluated_questions,
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(artifact, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return artifact


def main() -> int:
    settings = Settings()
    parser = argparse.ArgumentParser(
        description="Evaluate current local baseline retrieval without an LLM judge."
    )
    parser.add_argument(
        "--dataset",
        type=Path,
        default=settings.evaluation_dataset_path,
    )
    parser.add_argument("--output", type=Path, default=DEFAULT_RESULTS_PATH)
    arguments = parser.parse_args()
    artifact = run_evaluation(arguments.dataset, arguments.output)
    print(json.dumps(artifact["metrics"], ensure_ascii=False, indent=2))
    print(f"Saved: {arguments.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
