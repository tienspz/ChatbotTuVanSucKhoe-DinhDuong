"""Calibrate ``RERANKER_SCORE_THRESHOLD`` on the dev split.

For every dev question the script records the best cross-encoder score of the
retrieved candidates, then sweeps candidate thresholds. A question is
"accepted" when its best score is at least the threshold. The chosen threshold
maximises F1 between answerable and unanswerable questions while keeping at
least ``--min-recall`` of the answerable questions accepted.

The dev split is used for calibration only; the eval split stays untouched
until the final measurement.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT / "backend"))

from app.rag.config import CHROMA_DIR, COLLECTION_NAME  # noqa: E402
from app.services.evaluation.retrieval import (  # noqa: E402
    load_retrieval_evaluation_dataset,
)
from app.services.retrieval.rag_search import RagKnowledgeSearchService  # noqa: E402

DEFAULT_DATASET = PROJECT_ROOT / "eval/retrieval_questions_dev.json"
DEFAULT_OUTPUT = PROJECT_ROOT / "artifacts/eval_results/reranker_calibration.json"


def collect_scores(dataset_path: Path, *, top_n: int) -> list[dict[str, Any]]:
    dataset = load_retrieval_evaluation_dataset(dataset_path)
    service = RagKnowledgeSearchService(
        default_top_k=top_n,
        persist_directory=CHROMA_DIR,
        collection_name=COLLECTION_NAME,
    )
    rows: list[dict[str, Any]] = []
    for index, question in enumerate(dataset.questions, start=1):
        try:
            results = service.search(question.question)
        except Exception as exc:
            print(f"  retrieval failed for {question.id}: {type(exc).__name__}")
            continue
        scores = [
            float(result.metadata.get("rerank_score"))
            for result in results
            if result.metadata.get("rerank_score") is not None
        ]
        rows.append(
            {
                "id": question.id,
                "answerable": bool(question.answerable),
                "situation": question.situation,
                "max_rerank_score": max(scores) if scores else None,
            }
        )
        print(f"  {index}/{len(dataset.questions)} {question.id} -> {rows[-1]['max_rerank_score']}")
    return rows


def sweep(rows: list[dict[str, Any]], *, min_recall: float) -> dict[str, Any]:
    candidates = sorted(
        {row["max_rerank_score"] for row in rows if row["max_rerank_score"] is not None}
    )
    answerable = [row for row in rows if row["answerable"]]
    unanswerable = [row for row in rows if not row["answerable"]]
    if not answerable:
        raise SystemExit("No answerable dev questions with reranker scores")

    best: dict[str, Any] | None = None
    curve: list[dict[str, Any]] = []
    for threshold in candidates:
        accepted_answerable = [
            row for row in answerable if (row["max_rerank_score"] or -1e9) >= threshold
        ]
        accepted_unanswerable = [
            row for row in unanswerable if (row["max_rerank_score"] or -1e9) >= threshold
        ]
        recall = len(accepted_answerable) / len(answerable)
        false_accept = (
            len(accepted_unanswerable) / len(unanswerable) if unanswerable else 0.0
        )
        precision = (
            len(accepted_answerable)
            / max(1, len(accepted_answerable) + len(accepted_unanswerable))
        )
        f1 = (
            2 * precision * recall / (precision + recall)
            if precision + recall
            else 0.0
        )
        entry = {
            "threshold": round(threshold, 6),
            "recall": round(recall, 4),
            "false_accept_rate": round(false_accept, 4),
            "precision": round(precision, 4),
            "f1": round(f1, 4),
        }
        curve.append(entry)
        if recall < min_recall:
            continue
        if best is None or entry["f1"] > best["f1"]:
            best = entry

    if best is None:
        best = max(curve, key=lambda item: item["f1"])
        best = {**best, "note": f"relaxed: no threshold kept recall >= {min_recall}"}
    return {"best": best, "curve": curve}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--top-n", type=int, default=24)
    parser.add_argument("--min-recall", type=float, default=0.9)
    args = parser.parse_args()

    if not args.dataset.is_file():
        raise SystemExit(f"Missing dev dataset: {args.dataset}")
    rows = collect_scores(args.dataset, top_n=args.top_n)
    result = sweep(rows, min_recall=args.min_recall)
    artifact = {
        "schema_version": 1,
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "dataset": args.dataset.as_posix(),
        "split": "dev",
        "top_n": args.top_n,
        "min_recall": args.min_recall,
        "collection": COLLECTION_NAME,
        "scores": rows,
        **result,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(artifact, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    best = result["best"]
    print(
        f"best threshold={best['threshold']} recall={best['recall']} "
        f"false_accept={best['false_accept_rate']} f1={best['f1']}"
    )
    print(f"Saved: {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
