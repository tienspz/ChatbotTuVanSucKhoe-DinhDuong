"""Compare Qwen (Ollama) and Gemini on the same frozen evaluation split.

It reads the artifacts produced by ``evaluate_retrieval.py`` and
``evaluate_answers.py`` (one per provider) and emits one comparison table with
retrieval quality, faithfulness, citation/refusal accuracy and latency.
"""

from __future__ import annotations

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUTPUT = PROJECT_ROOT / "artifacts/eval_results/qwen_vs_gemini.json"


def _load(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise SystemExit(f"Missing artifact: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def summarize(answers: dict[str, Any], quality: dict[str, Any]) -> dict[str, Any]:
    metrics = answers.get("metrics", {})
    quality_summary = quality.get("summary", {})
    latencies = [
        item.get("latency_ms")
        for item in answers.get("questions", [])
        if isinstance(item.get("latency_ms"), (int, float))
    ]
    latencies.sort()
    p95 = latencies[min(len(latencies) - 1, int(len(latencies) * 0.95))] if latencies else None
    return {
        "model": answers.get("configuration", {}).get("llm_model"),
        "provider": answers.get("configuration", {}).get("llm_provider"),
        "query_translation": answers.get("configuration", {}).get(
            "query_translation"
        ),
        "runtime_flags": answers.get("configuration", {}).get("runtime_flags"),
        "translation_failed_count": answers.get(
            "measurement_summary", {}
        ).get("translation_failed_count"),
        "measurement_status_counts": answers.get(
            "measurement_summary", {}
        ).get("measurement_status_counts"),
        "faithfulness": quality_summary.get("faithfulness"),
        "answer_relevance": quality_summary.get("answer_relevance"),
        "quality_backend": quality_summary.get("backend"),
        "citation_accuracy": metrics.get(
            "citation_accuracy", metrics.get("citation_validity")
        ),
        "citation_has_reference_rate": metrics.get(
            "citation_has_reference_rate", metrics.get("citation_validity")
        ),
        "citation_document_match_rate": metrics.get("citation_document_match_rate"),
        "citation_page_match_rate": metrics.get("citation_page_match_rate"),
        "citation_contract_valid_rate": metrics.get(
            "citation_contract_valid_rate", metrics.get("citation_validity")
        ),
        "refusal_with_source_count": metrics.get("refusal_with_source_count"),
        "refusal_accuracy": metrics.get("refusal_accuracy"),
        "rag_required_fact_coverage": metrics.get("rag_required_fact_coverage"),
        "hallucination_rate": metrics.get("hallucination_rate"),
        "average_latency_ms": round(sum(latencies) / len(latencies), 3) if latencies else None,
        "p95_latency_ms": p95,
    }


def summarize_retrieval(path: Path | None) -> dict[str, Any]:
    if path is None or not path.is_file():
        return {}
    artifact = _load(path)
    metrics = artifact.get("metrics", artifact)
    return {
        key: metrics.get(key)
        for key in ("recall_at_1", "recall_at_3", "recall_at_5", "mrr", "ndcg_at_5")
    }


def compare(
    qwen_answers: Path,
    gemini_answers: Path,
    qwen_quality: Path,
    gemini_quality: Path,
    retrieval: Path | None,
    output: Path,
    gemini_retrieval: Path | None = None,
) -> dict[str, Any]:
    qwen = summarize(_load(qwen_answers), _load(qwen_quality))
    gemini = summarize(_load(gemini_answers), _load(gemini_quality))
    retrieval_by_provider = {
        provider: metrics
        for provider, metrics in (
            ("qwen", summarize_retrieval(retrieval)),
            ("gemini", summarize_retrieval(gemini_retrieval)),
        )
        if metrics
    }
    artifact = {
        "schema_version": 1,
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "retrieval": retrieval_by_provider.get("qwen", {}),
        "retrieval_by_provider": retrieval_by_provider,
        "models": {"qwen": qwen, "gemini": gemini},
        "query_translation": qwen.get("query_translation"),
        "manual_checks_required": [
            "Thuật ngữ tiếng Anh trong ngoặc ở lần xuất hiện đầu tiên",
            "Số liệu và đơn vị đo (mg/mcg/IU/kcal) phải khớp nguồn",
            "Độ trôi chảy tiếng Việt trên 5 câu trả lời mẫu mỗi model",
        ],
        "warning": (
            "Chỉ số chỉ hợp lệ khi mỗi provider được đánh giá trên cùng tập "
            "eval và cùng snapshot Chroma; không so sánh artifact của các lần index khác nhau."
        ),
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(artifact, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return artifact


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--qwen-answers",
        type=Path,
        default=PROJECT_ROOT / "artifacts/eval_results/answer_qwen.json",
    )
    parser.add_argument(
        "--gemini-answers",
        type=Path,
        default=PROJECT_ROOT / "artifacts/eval_results/answer_gemini.json",
    )
    parser.add_argument(
        "--qwen-quality",
        type=Path,
        default=PROJECT_ROOT / "artifacts/eval_results/ragas_deepeval_qwen.json",
    )
    parser.add_argument(
        "--gemini-quality",
        type=Path,
        default=PROJECT_ROOT / "artifacts/eval_results/ragas_deepeval_gemini.json",
    )
    parser.add_argument(
        "--retrieval",
        type=Path,
        default=PROJECT_ROOT / "artifacts/eval_results/retrieval_eval.json",
    )
    parser.add_argument("--gemini-retrieval", type=Path)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    artifact = compare(
        args.qwen_answers,
        args.gemini_answers,
        args.qwen_quality,
        args.gemini_quality,
        args.retrieval,
        args.output,
        gemini_retrieval=args.gemini_retrieval,
    )
    print(json.dumps(artifact["models"], ensure_ascii=True, indent=2))
    print(f"Saved: {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
