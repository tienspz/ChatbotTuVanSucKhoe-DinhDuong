"""P6 run-to-run noise: compare repeated answer artifacts on the same code.

Reads existing evaluation artifacts and prints refusal labels per run, the
refusal accuracy of each run, its min-max range, and every case whose label
changed between runs. It runs no model and changes no measured number.

Usage:

    .\\.venv\\Scripts\\python.exe scripts/eval/p6_noise_compare.py \\
        artifacts/eval_results/p6_answer_qwen_run1.json \\
        artifacts/eval_results/p6_answer_qwen_run2.json \\
        artifacts/eval_results/p6_answer_qwen_run3.json
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RESULTS = ROOT / "artifacts" / "eval_results"
SPLIT = RESULTS / "p5_answer_split.json"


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
    out_path = RESULTS / "p6_noise_compare.json"
    for arg in sys.argv[1:]:
        if arg.startswith("--out="):
            out_path = ROOT / arg.split("=", 1)[1]
    if len(arguments) < 2:
        print("usage: p6_noise_compare.py <run1.json> <run2.json> [...] [--out=path]",
              file=sys.stderr)
        return 2
    runs = [load(Path(arg)) for arg in arguments]
    names = [Path(arg).name for arg in arguments]
    split = load(SPLIT)
    dev_ids = set(split["dev"]["ids"])
    test_ids = set(split["test"]["ids"])

    labels: dict[str, dict[str, str]] = {}
    for name, run in zip(names, runs):
        labels[name] = {case["id"]: label(case) for case in run["questions"]}

    all_ids = sorted(labels[names[0]])
    summary: dict = {"runs": names, "cases": len(all_ids), "per_run": {}, "unstable": {}}
    for name, run in zip(names, runs):
        lab = labels[name]
        measured = [v for v in lab.values() if v != "UNMEASURED"]
        correct = sum(1 for v in measured if v in ("TRUE_ANSWER", "TRUE_REFUSAL"))
        summary["per_run"][name] = {
            "measured": len(measured),
            "unmeasured": len(lab) - len(measured),
            "correct": correct,
            "refusal_accuracy": (correct / len(measured)) if measured else None,
            "false_refusal": sorted(k for k, v in lab.items() if v == "FALSE_REFUSAL"),
            "false_answer": sorted(k for k, v in lab.items() if v == "FALSE_ANSWER"),
        }
    accuracies = [
        block["refusal_accuracy"]
        for block in summary["per_run"].values()
        if block["refusal_accuracy"] is not None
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
    path = out_path
    path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    print(f"wrote {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
