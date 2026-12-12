"""Ablation of the retrieval stack on a dataset split (dev by default).

Configurations
--------------
``dense``             dense E5 only (baseline)
``hybrid``            dense VI + BM25 VI (no translation)
``hybrid_trans``      dense VI + dense EN + BM25 VI + BM25 EN (RRF)
``hybrid_rerank``     hybrid_trans + cross-encoder reranking

Every run reports Recall@1/3/5, MRR, nDCG@5 and a language-bias statistic: how
often a chunk in a different language than the gold document outranks the gold
document. Translations are cached to JSONL so repeated runs are reproducible
and do not re-call the model.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Callable

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT / "backend"))

from app.rag import search as search_module  # noqa: E402
from app.rag.bm25_index import Bm25Index  # noqa: E402
from app.rag.config import (  # noqa: E402
    CHROMA_DIR,
    COLLECTION_NAME,
    HYBRID_CANDIDATES,
    RERANKER_MODEL,
    RERANKER_TOP_N,
    RRF_K,
)
from app.rag.reranker import rerank  # noqa: E402
from app.rag.vectorstore import collection_count  # noqa: E402
from app.services.evaluation.retrieval import (  # noqa: E402
    evaluate_ranked_results,
    judge_result,
    load_retrieval_evaluation_dataset,
)
from app.services.retrieval.rag_search import RagKnowledgeSearchService  # noqa: E402

DEFAULT_DATASET = PROJECT_ROOT / "eval/retrieval_questions_dev.json"
DEFAULT_OUTPUT = PROJECT_ROOT / "artifacts/eval_results/ablation_dev.json"
TRANSLATION_CACHE = PROJECT_ROOT / "artifacts/eval_results/translation_cache.jsonl"


def _load_cache() -> dict[str, str]:
    cache: dict[str, str] = {}
    if TRANSLATION_CACHE.is_file():
        for line in TRANSLATION_CACHE.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            row = json.loads(line)
            cache[row["question"]] = row["translation"]
    return cache


def _save_cache(cache: dict[str, str]) -> None:
    TRANSLATION_CACHE.parent.mkdir(parents=True, exist_ok=True)
    TRANSLATION_CACHE.write_text(
        "".join(
            json.dumps({"question": question, "translation": value}, ensure_ascii=False) + "\n"
            for question, value in cache.items()
        ),
        encoding="utf-8",
    )


def translations_for(questions: list[Any], *, offline: bool) -> dict[str, str | None]:
    cache = _load_cache()
    if offline:
        return {question.question: cache.get(question.question) for question in questions}
    missing = [question.question for question in questions if question.question not in cache]
    if missing:
        from app.core.config import Settings
        from app.services.retrieval.query_translation import QueryTranslationService

        service = QueryTranslationService.from_settings(Settings(_env_file=None))
        for index, question in enumerate(missing, start=1):
            try:
                cache[question] = service.translate(question)
            except Exception as exc:  # provider offline: keep the dense branch usable
                print(f"  translation failed ({type(exc).__name__}) for: {question[:60]}")
            print(f"  translated {index}/{len(missing)}")
        _save_cache(cache)
    return {question.question: cache.get(question.question) for question in questions}


def _hits_to_results(hits: list[dict[str, Any]], top_k: int) -> list[Any]:
    from app.services.vector_store.models import VectorSearchResult

    results = []
    for hit in hits[:top_k]:
        metadata = dict(hit.get("metadata") or {})
        # The corpus stores ``doc_id``; the evaluator judges ``document_id``.
        metadata.setdefault("document_id", metadata.get("doc_id"))
        metadata.setdefault("page_number", metadata.get("page_start"))
        score = float(hit.get("score", 0.0))
        results.append(
            VectorSearchResult(
                chunk_id=str(metadata.get("chunk_id") or hit.get("chunk_id") or "unknown"),
                text=str(hit.get("text") or ""),
                distance=max(0.0, 1.0 - score),
                relevance_score=score,
                metadata=metadata,
            )
        )
    return results


def _dense(query: str, k: int) -> list[dict[str, Any]]:
    return search_module.search(query, k=k, persist_directory=CHROMA_DIR,
                                collection_name=COLLECTION_NAME)


def _hybrid(
    query: str,
    k: int,
    translated: str | None,
    *,
    rerank_language_query: str | None = None,
) -> list[dict[str, Any]]:
    return search_module.hybrid_search(
        query,
        k=k,
        translated_query=translated,
        persist_directory=CHROMA_DIR,
        collection_name=COLLECTION_NAME,
    ) if rerank_language_query is None else search_module.hybrid_search(
        query,
        k=k,
        translated_query=translated,
        persist_directory=CHROMA_DIR,
        collection_name=COLLECTION_NAME,
    )


CONFIGS: dict[str, dict[str, Any]] = {
    "dense": {},
    "hybrid": {"translation": False},
    "hybrid_trans": {"translation": True},
    "hybrid_rerank": {"translation": True, "rerank": "rank"},
    "hybrid_rerank_bi": {"translation": True, "rerank": "language"},
    "hybrid_rerank_w": {
        "translation": True,
        "rerank": "language",
        "weights": {"dense_vi": 1.0, "dense_en": 1.6, "bm25_vi": 1.0, "bm25_en": 1.6},
    },
}


def run_config(
    name: str,
    dataset: Any,
    translations: dict[str, str | None],
    *,
    top_k: int,
    rerank_model: str,
) -> dict[str, Any]:
    options = CONFIGS[name]
    evaluated: list[dict[str, Any]] = []
    language_bias = 0
    answerable = 0
    started = time.perf_counter()
    for index, question in enumerate(dataset.questions, start=1):
        query = question.question
        translated = translations.get(query) if options.get("translation") else None
        if name == "dense":
            hits = _dense(query, max(top_k, HYBRID_CANDIDATES))
        else:
            rerank_mode = options.get("rerank")
            hits = search_module.hybrid_search(
                query,
                k=top_k if rerank_mode else max(top_k, HYBRID_CANDIDATES),
                translated_query=translated,
                branch_weights=options.get("weights"),
                rerank_query=query,
                rerank_language_query=translated if rerank_mode == "language" else None,
                persist_directory=CHROMA_DIR,
                collection_name=COLLECTION_NAME,
            )
        results = _hits_to_results(hits, top_k)

        judgments = [judge_result(question, result) for result in results]
        ranked = [
            {
                **judgment,
                "rank": position,
                "document": result.metadata.get("document_id"),
                "language": result.metadata.get("language"),
                "text": result.text[:200],
            }
            for position, (judgment, result) in enumerate(
                zip(judgments, results, strict=False), start=1
            )
        ]
        if question.answerable:
            answerable += 1
            gold_rank = next((item["rank"] for item in ranked if item["relevant"]), None)
            if gold_rank is None or gold_rank > 1:
                first = ranked[0] if ranked else None
                if (
                    first is not None
                    and first["language"] == "vi"
                    and question.category != "vi_chat"
                ):
                    language_bias += 1
        evaluated.append({**question.model_dump(mode="json"), "results": ranked})
        if index % 10 == 0:
            print(f"  {name}: {index}/{len(dataset.questions)}")
    metrics = evaluate_ranked_results(evaluated, cutoffs=(1, 3, 5))
    metrics["language_bias_rate"] = (
        round(language_bias / answerable, 6) if answerable else None
    )
    metrics["latency_ms_total"] = round((time.perf_counter() - started) * 1000, 1)
    return metrics


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument(
        "--configs",
        default="dense,hybrid,hybrid_trans,hybrid_rerank",
        help="Comma separated subset of dense,hybrid,hybrid_trans,hybrid_rerank",
    )
    parser.add_argument("--top-k", type=int, default=5)
    parser.add_argument("--reranker-model", default=RERANKER_MODEL)
    parser.add_argument("--offline", action="store_true", help="Use only cached translations")
    args = parser.parse_args()

    dataset = load_retrieval_evaluation_dataset(args.dataset)
    if collection_count(persist_directory=CHROMA_DIR, collection_name=COLLECTION_NAME) == 0:
        raise SystemExit("Chroma collection is empty; run `python -m app.rag.ingest` first")
    translations = translations_for(list(dataset.questions), offline=args.offline)

    configs = [name.strip() for name in args.configs.split(",") if name.strip()]
    results: dict[str, Any] = {}
    for name in configs:
        print(f"[{name}]")
        results[name] = run_config(
            name,
            dataset,
            translations,
            top_k=args.top_k,
            rerank_model=args.reranker_model,
        )

    artifact = {
        "schema_version": 1,
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "dataset": args.dataset.as_posix(),
        "split": dataset.split,
        "configuration": {
            "collection": COLLECTION_NAME,
            "hybrid_candidates": HYBRID_CANDIDATES,
            "rrf_k": RRF_K,
            "reranker_top_n": RERANKER_TOP_N,
            "reranker_model": args.reranker_model,
            "top_k": args.top_k,
            "translation_cache": TRANSLATION_CACHE.as_posix(),
        },
        "results": results,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(artifact, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    for name, metrics in results.items():
        print(
            f"{name}: recall@5={metrics['recall_at_5']:.3f} mrr={metrics['mrr']:.3f} "
            f"ndcg@5={metrics['ndcg_at_5']:.3f} lang_bias={metrics['language_bias_rate']}"
        )
    print(f"Saved: {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
