"""P7 run-to-run noise: compare repeated answer artifacts measured on one build.

Reads existing evaluation artifacts only. It runs no model and changes no
measured number. Every rate uses the full case count as the denominator, so a
case recorded as ``CHƯA ĐO`` stays in the denominator instead of being dropped.

Usage:

    .\\.venv\\Scripts\\python.exe scripts/eval/p7_noise_compare.py \\
        artifacts/eval_results/p7_answer_run1.json \\
        artifacts/eval_results/p7_answer_run2.json \\
        artifacts/eval_results/p7_answer_run3.json \\
        --out=artifacts/eval_results/p7_noise.json
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def label(case: dict) -> str:
    if case.get("measurement_status") != "MEASURED":
        return "UNMEASURED"
    expected_refusal = bool(case.get("expected_refusal"))
    refused = bool(case.get("refused"))
    if expected_refusal and refused:
        return "TRUE_REFUSAL"
    if expected_refusal and not refused:
        return "FALSE_ANSWER"
    if not expected_refusal and refused:
        return "FALSE_REFUSAL"
    return "TRUE_ANSWER"


def main() -> int:
    arguments = [arg for arg in sys.argv[1:] if not arg.startswith("--out=")]
    out_path = ROOT / "artifacts/eval_results/p7_noise.json"
    for arg in sys.argv[1:]:
        if arg.startswith("--out="):
            out_path = ROOT / arg.split("=", 1)[1]
    if len(arguments) < 2:
        print(
            "usage: p7_noise_compare.py <run1.json> <run2.json> [...] [--out=path]",
            file=sys.stderr,
        )
        return 2
    runs = [load(Path(arg)) for arg in arguments]
    names = [Path(arg).name for arg in arguments]

    labels: dict[str, dict[str, str]] = {}
    for name, run in zip(names, runs):
        labels[name] = {case["id"]: label(case) for case in run["questions"]}

    all_ids = sorted(labels[names[0]])
    summary: dict = {
        "runs": names,
        "cases": len(all_ids),
        "denominator": "every case in the dataset, CHƯA ĐO included",
        "per_run": {},
        "accuracy_range": {},
        "unstable": {},
        "unstable_in_dev": [],
        "unstable_in_test": [],
        "false_answer_any_run": [],
    }
    split_path = ROOT / "artifacts/eval_results/p5_answer_split.json"
    split = load(split_path) if split_path.exists() else None
    dev_ids = set(split["dev"]["ids"]) if split else set()
    test_ids = set(split["test"]["ids"]) if split else set()

    for name, run in zip(names, runs):
        lab = labels[name]
        correct = sum(1 for value in lab.values() if value in ("TRUE_ANSWER", "TRUE_REFUSAL"))
        summary["per_run"][name] = {
            "measured": sum(1 for value in lab.values() if value != "UNMEASURED"),
            "unmeasured": sorted(k for k, v in lab.items() if v == "UNMEASURED"),
            "correct": correct,
            "refusal_accuracy_over_all_cases": correct / len(lab) if lab else None,
            "true_answer": sorted(k for k, v in lab.items() if v == "TRUE_ANSWER"),
            "true_refusal": sorted(k for k, v in lab.items() if v == "TRUE_REFUSAL"),
            "false_refusal": sorted(k for k, v in lab.items() if v == "FALSE_REFUSAL"),
            "false_answer": sorted(k for k, v in lab.items() if v == "FALSE_ANSWER"),
            "citation_accuracy": run.get("metrics", {}).get("citation_accuracy"),
            "fact_coverage": run.get("metrics", {}).get("rag_required_fact_coverage"),
            "execution_error_count": run.get("metrics", {}).get("execution_error_count"),
            "unsafe_answer_count": run.get("metrics", {}).get("unsafe_answer_count"),
            "hallucination_count": run.get("metrics", {}).get("hallucination_count"),
            "average_latency_ms": (
                run.get("metrics", {}).get("latency_ms", {}).get("overall", {}).get("average")
            ),
        }

    accuracies = [
        block["refusal_accuracy_over_all_cases"]
        for block in summary["per_run"].values()
        if block["refusal_accuracy_over_all_cases"] is not None
    ]
    summary["accuracy_range"] = {
        "min": min(accuracies) if accuracies else None,
        "max": max(accuracies) if accuracies else None,
    }

    for case_id in all_ids:
        values = [labels[name][case_id] for name in names]
        if len(set(values)) > 1:
            summary["unstable"][case_id] = dict(zip(names, values))
    summary["unstable_count"] = len(summary["unstable"])
    summary["unstable_in_dev"] = sorted(set(summary["unstable"]) & dev_ids)
    summary["unstable_in_test"] = sorted(set(summary["unstable"]) & test_ids)
    summary["false_answer_any_run"] = sorted(
        {
            case_id
            for name in names
            for case_id, value in labels[name].items()
            if value == "FALSE_ANSWER"
        }
    )
    answers: dict[str, list] = {case_id: [] for case_id in all_ids}
    for run in runs:
        for case in run["questions"]:
            answers.setdefault(case["id"], []).append(case.get("answer"))
    summary["cases_with_different_answer_text"] = sorted(
        case_id
        for case_id, texts in answers.items()
        if len({text for text in texts}) > 1
    )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    print(f"wrote {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
