"""P5 diagnostics: rebuild refusal confusion matrices and per-case causes.

Reads only existing artifacts under ``artifacts/eval_results/`` and the frozen
gold datasets in ``eval/``. It runs no model and changes no measured number.

Usage (from the project root, with the local venv):

    .\\.venv\\Scripts\\python.exe scripts/eval/p5_diagnose.py

Writes ``artifacts/eval_results/p5_diagnosis.json``.
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RESULTS = ROOT / "artifacts" / "eval_results"
EVAL = ROOT / "eval"

ANSWER_ARTIFACTS = {
    "qwen": "answer_qwen_gold_v2_p4_baseline.json",
    "gemini": "answer_gemini_gold_v2_p4_baseline.json",
}
E2E_ARTIFACTS = {
    "qwen": "task17_e2e_qwen_30_p4_gold_v2.json",
    "gemini": "task17_e2e_gemini_29_p4_gold_v2.json",
}
RETRIEVAL_ARTIFACTS = {
    "qwen": "retrieval_qwen_gold_v2_p4_after_translation.json",
    "gemini": "retrieval_gemini_gold_v2_p4_after_translation.json",
}
DEV_RETRIEVAL_ARTIFACTS = {
    "qwen": "retrieval_qwen_gold_v2_dev_p4_after_translation.json",
    "gemini": "retrieval_gemini_gold_v2_dev_p4_after_translation.json",
}


def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def dev_ids() -> set[str]:
    data = load(EVAL / "retrieval_questions_dev.json")
    return {item["id"] for item in data["questions"]}


def retrieval_recall(path: Path, ids: set[str]) -> dict:
    """Recall@5 over one id subset, counting answerable, measured cases only."""
    data = load(path)
    answerable = measured = hits = 0
    per_case = {}
    for case in data["questions"]:
        if case["id"] not in ids or not case.get("answerable"):
            continue
        answerable += 1
        per_case[case["id"]] = case.get("measurement_status")
        if case.get("measurement_status") != "MEASURED":
            continue
        measured += 1
        top5 = [r for r in case.get("results", []) if r["rank"] <= 5]
        hit = any(r.get("relevant") for r in top5)
        per_case[case["id"]] = {"status": case["measurement_status"], "hit": hit}
        hits += int(hit)
    return {
        "answerable": answerable,
        "measured": measured,
        "hits": hits,
        "recall_at_5": (hits / measured) if measured else None,
        "cases": per_case,
    }


def refusal_label(case: dict) -> str:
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


def answer_case_row(case: dict) -> dict:
    evidence_docs = [e.get("document_id") for e in case.get("evidence") or []]
    evidence_pairs = [
        (e.get("document_id"), e.get("page_number")) for e in case.get("evidence") or []
    ]
    gold_doc = case.get("expected_source_document")
    gold_page = case.get("expected_page")
    debug = case.get("advisor_debug") or {}
    return {
        "id": case["id"],
        "label": refusal_label(case),
        "answer": (case.get("answer") or "")[:160],
        "measurement_status": case.get("measurement_status"),
        "route": case.get("actual_route"),
        "route_correct": case.get("route_correct"),
        "llm_called": case.get("llm_called"),
        "execution_error": case.get("execution_error"),
        "failure_causes": case.get("failure_causes") or [],
        "sufficiency_reason": debug.get("sufficiency_reason"),
        "route_reason": debug.get("route_reason"),
        "evidence_count": case.get("evidence_count"),
        "gold_doc": gold_doc,
        "gold_page": gold_page,
        "gold_doc_in_evidence": gold_doc in evidence_docs if gold_doc else None,
        "gold_page_in_evidence": (gold_doc, gold_page) in evidence_pairs,
        "evidence_docs": evidence_docs,
    }


def e2e_case_row(case: dict) -> dict:
    sources = case.get("sources") or []
    source_docs = [s.get("document_id") for s in sources]
    gold_doc = case.get("expected_source_document")
    return {
        "id": case["id"],
        "label": refusal_label(case),
        "answer": (case.get("answer") or "")[:160],
        "measurement_status": case.get("measurement_status"),
        "route": case.get("actual_route"),
        "route_correct": case.get("route_correct"),
        "llm_called": case.get("llm_called"),
        "http_status": case.get("http_status"),
        "error_category": case.get("error_category"),
        "failure_causes": case.get("failure_causes") or [],
        "gold_doc": gold_doc,
        "gold_doc_in_sources": gold_doc in source_docs if gold_doc else None,
        "sources_count": len(sources),
        "citation_valid": case.get("citation_valid"),
        "fact_coverage": case.get("fact_coverage"),
        "latency_ms": case.get("latency_ms"),
    }


def confusion(rows: list[dict]) -> dict:
    counter = Counter(row["label"] for row in rows)
    measured = [row for row in rows if row["label"] != "UNMEASURED"]
    correct = sum(1 for row in measured if row["label"] in ("TRUE_ANSWER", "TRUE_REFUSAL"))
    return {
        "counts": dict(sorted(counter.items())),
        "measured": len(measured),
        "unmeasured": counter.get("UNMEASURED", 0),
        "refusal_accuracy": (correct / len(measured)) if measured else None,
        "false_refusal_ids": [r["id"] for r in rows if r["label"] == "FALSE_REFUSAL"],
        "false_answer_ids": [r["id"] for r in rows if r["label"] == "FALSE_ANSWER"],
        "true_refusal_ids": [r["id"] for r in rows if r["label"] == "TRUE_REFUSAL"],
        "true_answer_ids": [r["id"] for r in rows if r["label"] == "TRUE_ANSWER"],
        "unmeasured_ids": [r["id"] for r in rows if r["label"] == "UNMEASURED"],
    }


def main() -> None:
    dev = dev_ids()
    dev_data = load(EVAL / "retrieval_questions_dev.json")["questions"]
    eval_data = load(EVAL / "retrieval_questions.json")["questions"]
    eval_ids = {item["id"] for item in eval_data}
    dev_questions = {item["question"].strip().casefold() for item in dev_data}
    eval_questions = {item["question"].strip().casefold() for item in eval_data}

    report: dict = {
        "split_note": {
            "dev_case_count": len(dev_data),
            "eval_case_count": len(eval_data),
            "id_intersection": sorted(dev & eval_ids),
            "question_intersection_count": len(dev_questions & eval_questions),
            "contains_40_case_subset": False,
        },
        "retrieval": {
            "dev_30": retrieval_recall(RESULTS / DEV_RETRIEVAL_ARTIFACTS["qwen"], dev),
            "dev_30_gemini": retrieval_recall(
                RESULTS / DEV_RETRIEVAL_ARTIFACTS["gemini"], dev
            ),
            "eval_70": retrieval_recall(RESULTS / RETRIEVAL_ARTIFACTS["qwen"], eval_ids),
            "eval_70_gemini": retrieval_recall(
                RESULTS / RETRIEVAL_ARTIFACTS["gemini"], eval_ids
            ),
        },
        "answer": {},
        "e2e": {},
    }

    for provider, filename in ANSWER_ARTIFACTS.items():
        data = load(RESULTS / filename)
        rows = [answer_case_row(c) for c in data["questions"]]
        report["answer"][provider] = {
            "artifact": filename,
            "metrics": data["metrics"],
            "confusion": confusion(rows),
            "cases": rows,
        }

    for provider, filename in E2E_ARTIFACTS.items():
        data = load(RESULTS / filename)
        rows = [e2e_case_row(c) for c in data["cases"]]
        report["e2e"][provider] = {
            "artifact": filename,
            "metrics": data["metrics"],
            "confusion": confusion(rows),
            "cases": rows,
        }

    out = RESULTS / "p5_diagnosis.json"
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    for split in ("answer", "e2e"):
        for provider in ("qwen", "gemini"):
            block = report[split][provider]["confusion"]
            print(f"== {split} {provider}: {json.dumps(block['counts'], ensure_ascii=False)}")
            print(f"   measured={block['measured']} unmeasured={block['unmeasured']} "
                  f"refusal_accuracy={block['refusal_accuracy']}")
            print(f"   false_refusal={block['false_refusal_ids']}")
            print(f"   false_answer={block['false_answer_ids']}")
    for key, block in report["retrieval"].items():
        print(f"== retrieval {key}: {block['hits']}/{block['measured']} "
              f"answerable={block['answerable']} recall@5={block['recall_at_5']}")
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
