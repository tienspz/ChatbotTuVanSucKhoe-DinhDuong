"""P5 before/after comparison on the frozen answer split.

Loads the P4 baseline answer artifact and a P5 re-run artifact, then reports the
refusal confusion matrix per split (dev/test) before and after the slice.
It reads existing artifacts only and runs no model.

Usage:

    .\\.venv\\Scripts\\python.exe scripts/eval/p5_compare_after.py \
        artifacts/eval_results/p5_answer_qwen_after_thousands_fix.json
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


def summarize(data: dict, ids: set[str]) -> dict:
    rows = [c for c in data["questions"] if c["id"] in ids]
    labels = {c["id"]: label(c) for c in rows}
    measured = [v for v in labels.values() if v != "UNMEASURED"]
    correct = sum(1 for v in measured if v in ("TRUE_ANSWER", "TRUE_REFUSAL"))
    return {
        "measured": len(measured),
        "unmeasured": len(labels) - len(measured),
        "correct": correct,
        "refusal_accuracy": (correct / len(measured)) if measured else None,
        "false_refusal": sorted(k for k, v in labels.items() if v == "FALSE_REFUSAL"),
        "false_answer": sorted(k for k, v in labels.items() if v == "FALSE_ANSWER"),
        "labels": labels,
    }


def main() -> int:
    if len(sys.argv) != 2:
        print("usage: p5_compare_after.py <after-artifact>", file=sys.stderr)
        return 2
    split = load(SPLIT)
    baseline = load(
        RESULTS
        / ("answer_qwen_gold_v2_p4_baseline.json" if "qwen" in sys.argv[1] else "answer_gemini_gold_v2_p4_baseline.json")
    )
    after = load(Path(sys.argv[1]))
    out: dict = {"after_artifact": sys.argv[1], "seed": split["seed"], "splits": {}}
    for name in ("dev", "test"):
        ids = set(split[name]["ids"])
        before_block = summarize(baseline, ids)
        after_block = summarize(after, ids)
        changes = {
            case_id: [before_block["labels"][case_id], after_block["labels"][case_id]]
            for case_id in sorted(ids)
            if before_block["labels"][case_id] != after_block["labels"][case_id]
        }
        out["splits"][name] = {
            "before": {k: v for k, v in before_block.items() if k != "labels"},
            "after": {k: v for k, v in after_block.items() if k != "labels"},
            "changes": changes,
        }
    out["full"] = {
        "before": {
            k: v for k, v in summarize(baseline, {c["id"] for c in baseline["questions"]}).items() if k != "labels"
        },
        "after": {
            k: v for k, v in summarize(after, {c["id"] for c in after["questions"]}).items() if k != "labels"
        },
    }
    path = RESULTS / (Path(sys.argv[1]).stem + "_compare.json")
    path.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(out, ensure_ascii=False, indent=1))
    print(f"wrote {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
