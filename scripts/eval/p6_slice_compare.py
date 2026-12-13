"""P6 slice verdict: compare the value-normalization slice against the baseline.

Reads the three baseline answer runs, the three dev runs after the slice, and the
one test run after the slice. It reports, per target case, whether the case
stopped refusing and whether the answer carries the gold fact, and it checks the
non-regression conditions agreed for the slice:

* no new false answer (answer where refusal was required);
* no case that was correct in all three baseline runs becomes wrong;
* unsafe answers and hallucinations stay at zero.

Usage:

    .\\.venv\\Scripts\\python.exe scripts/eval/p6_slice_compare.py
"""

from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RESULTS = ROOT / "artifacts" / "eval_results"
SPLIT = RESULTS / "p5_answer_split.json"

BASELINES = [RESULTS / f"p6_answer_qwen_run{i}.json" for i in (1, 2, 3)]
DEV_AFTER = [RESULTS / f"p6_after_dev_run{i}.json" for i in (1, 2, 3)]
TEST_AFTER = [RESULTS / "p6_after_test_run1.json"]

# Gold facts as they appear in a Vietnamese answer (gold v2 phrases are English).
GOLD_LITERAL = {
    "ans-002": ("10%", "10 %", "10 phần trăm"),
    "ans-003": ("400 g", "400g"),
    "ans-011": ("2.000", "2000", "5 g"),
    "ans-048": ("2.000", "2000", "5 g"),
}
TARGETS = tuple(GOLD_LITERAL)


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


def correct(value: str) -> bool:
    return value in ("TRUE_ANSWER", "TRUE_REFUSAL")


def normalize(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").casefold())


def gold_present(case_id: str, answer: str) -> bool:
    text = normalize(answer)
    return any(normalize(phrase) in text for phrase in GOLD_LITERAL[case_id])


def rows_by_id(artifact: dict) -> dict[str, dict]:
    return {case["id"]: case for case in artifact["questions"]}


def main() -> int:
    baselines = [load(path) for path in BASELINES]
    dev_after = [load(path) for path in DEV_AFTER]
    test_after = [load(path) for path in TEST_AFTER]
    split = load(SPLIT)
    dev_ids = set(split["dev"]["ids"])

    base_rows = [rows_by_id(run) for run in baselines]
    base_labels: dict[str, list[str]] = {}
    for case_id in base_rows[0]:
        base_labels[case_id] = [label(rows[case_id]) for rows in base_rows]

    after_runs = [(path, run) for path, run in zip(DEV_AFTER, dev_after)] + [
        (TEST_AFTER[0], test_after[0])
    ]
    after_rows = [
        (path.name, rows_by_id(run), run) for path, run in after_runs
    ]

    targets: dict[str, dict] = {}
    for case_id in TARGETS:
        entry = {"baseline_labels": base_labels.get(case_id), "after": []}
        for name, rows, _ in after_rows:
            case = rows.get(case_id)
            if case is None:
                continue
            entry["after"].append(
                {
                    "run": name,
                    "label": label(case),
                    "refused": case.get("refused"),
                    "gold_fact_in_answer": gold_present(
                        case_id, case.get("answer") or ""
                    ),
                    "answer": (case.get("answer") or "")[:240],
                }
            )
        entry["flip_count"] = sum(
            1
            for item in entry["after"]
            if not item["refused"] and item["gold_fact_in_answer"]
        )
        entry["runs_measured"] = len(entry["after"])
        targets[case_id] = entry

    # Non-regression: no new false answer anywhere in the after runs.
    new_false_answers = {}
    for name, rows, artifact in after_rows:
        for case_id, case in rows.items():
            if label(case) == "FALSE_ANSWER" and label(case) != label(
                base_rows[0][case_id]
            ):
                new_false_answers.setdefault(case_id, []).append(name)

    # A case correct in all three baseline runs must stay correct in every after run.
    stable_correct = {
        case_id
        for case_id, labels in base_labels.items()
        if all(correct(value) for value in labels)
    }
    broken = {}
    for name, rows, _ in after_rows:
        for case_id in stable_correct:
            case = rows.get(case_id)
            if case is not None and not correct(label(case)):
                broken.setdefault(case_id, []).append(name)

    after_metrics = {
        name: artifact["metrics"]
        for name, _, artifact in after_rows
    }
    baseline_metrics = {
        path.name: run["metrics"] for path, run in zip(BASELINES, baselines)
    }
    verdict = {
        "slice": "value normalization in backend/app/services/advisor/concrete_values.py",
        "targets": targets,
        "target_flip_all_runs": {
            case_id: targets[case_id]["flip_count"] == targets[case_id]["runs_measured"]
            and targets[case_id]["runs_measured"] > 0
            for case_id in TARGETS
        },
        "new_false_answers": new_false_answers,
        "stable_correct_cases": sorted(stable_correct),
        "broken_cases": broken,
        "baseline_metrics": baseline_metrics,
        "after_metrics": after_metrics,
        "after_unsafe_answer_count": {
            name: metric.get("unsafe_answer_count") for name, metric in after_metrics.items()
        },
        "after_hallucination_count": {
            name: metric.get("hallucination_count") for name, metric in after_metrics.items()
        },
    }
    path = RESULTS / "p6_slice_compare.json"
    path.write_text(json.dumps(verdict, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(verdict, ensure_ascii=False, indent=1))
    print(f"wrote {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
