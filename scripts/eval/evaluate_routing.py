"""Evaluate the deterministic health and nutrition query router without an LLM judge."""

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


PROJECT_ROOT = Path(__file__).resolve().parents[2]
BACKEND_ROOT = PROJECT_ROOT / "backend"
sys.path.insert(0, str(BACKEND_ROOT))

from app.services.document.manifest import load_dataset_manifest  # noqa: E402
from app.services.evaluation.routing import (  # noqa: E402
    calculate_routing_metrics,
    load_routing_evaluation_dataset,
)
from app.services.structured.factory import build_structured_query_service  # noqa: E402


DEFAULT_MANIFEST_PATH = PROJECT_ROOT / "artifacts/structured_data/manifests/health-nutrition-vn.json"
DEFAULT_DATASET_PATH = PROJECT_ROOT / "eval/routing_questions.json"
DEFAULT_RESULTS_PATH = PROJECT_ROOT / "artifacts/eval_results/baseline_routing_results.json"


def run_routing_evaluation(
    dataset_path: Path,
    manifest_path: Path,
    output_path: Path,
) -> dict[str, Any]:
    dataset = load_routing_evaluation_dataset(dataset_path)
    service = build_structured_query_service(load_dataset_manifest(manifest_path))
    results: list[dict[str, Any]] = []
    for question in dataset.questions:
        routed = service.query(question.question)
        actual_route = routed.route.value
        expected_route = question.expected_route.value
        results.append(
            {
                "id": question.id,
                "question": question.question,
                "expected_route": expected_route,
                "actual_route": actual_route,
                "correct": actual_route == expected_route,
                "reason": routed.reason,
                "normalized_query": routed.normalized_query,
            }
        )

    artifact = {
        "schema_version": 1,
        "evaluation_name": dataset.name,
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "router_type": "deterministic_rules",
        "metrics": calculate_routing_metrics(results),
        "questions": results,
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(artifact, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return artifact


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Evaluate deterministic structured/RAG query routing."
    )
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET_PATH)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST_PATH)
    parser.add_argument("--output", type=Path, default=DEFAULT_RESULTS_PATH)
    arguments = parser.parse_args()
    artifact = run_routing_evaluation(
        arguments.dataset,
        arguments.manifest,
        arguments.output,
    )
    print(json.dumps(artifact["metrics"], ensure_ascii=False, indent=2))
    print(f"Saved: {arguments.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
