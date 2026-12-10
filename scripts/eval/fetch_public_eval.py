#!/usr/bin/env python3
"""Fetch small public evaluation subsets (never indexed into the knowledge base)."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except AttributeError:
        pass

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUTPUT = PROJECT_ROOT / "eval" / "public"

SPECS: tuple[dict[str, Any], ...] = (
    {
        "dataset": "pubmedqa",
        "hf_name": "qiaojin/PubMedQA",
        "hf_config": "pqa_labeled",
        "split": "train",
        "url": "https://huggingface.co/datasets/qiaojin/PubMedQA",
        "license": "See dataset card; PubMed abstracts retain publisher copyright (eval only)",
        "purpose": "Biomedical yes/no/maybe QA grounded in abstracts",
    },
    {
        "dataset": "medmcqa",
        "hf_name": "openlifescienceai/medmcqa",
        "hf_config": None,
        "split": "train",
        "url": "https://huggingface.co/datasets/openlifescienceai/medmcqa",
        "license": "See dataset card (eval only)",
        "purpose": "Medical multiple-choice knowledge",
    },
    {
        "dataset": "medqa_usmle",
        "hf_name": "GBaker/MedQA-USMLE-4-options",
        "hf_config": None,
        "split": "train",
        "url": "https://huggingface.co/datasets/GBaker/MedQA-USMLE-4-options",
        "license": "See dataset card (eval only)",
        "purpose": "USMLE-style medical multiple-choice",
    },
)


def _normalize_pubmedqa(row: dict[str, Any], index: int) -> dict[str, Any]:
    context = row.get("context") or {}
    contexts = context.get("contexts") if isinstance(context, dict) else None
    return {
        "id": str(row.get("pubid") or f"pubmedqa-{index}"),
        "question": row.get("question"),
        "context": " ".join(contexts or []),
        "answer": row.get("long_answer"),
        "label": row.get("final_decision"),
    }


def _normalize_medmcqa(row: dict[str, Any], index: int) -> dict[str, Any]:
    options = {
        "A": row.get("opa"),
        "B": row.get("opb"),
        "C": row.get("opc"),
        "D": row.get("opd"),
    }
    correct_index = str(row.get("cop") or "").strip()
    correct = {"1": "A", "2": "B", "3": "C", "4": "D"}.get(correct_index)
    return {
        "id": str(row.get("id") or f"medmcqa-{index}"),
        "question": row.get("question"),
        "options": options,
        "answer": options.get(correct or ""),
        "answer_idx": correct,
        "explanation": row.get("exp"),
        "subject": row.get("subject_name"),
        "topic": row.get("topic_name"),
    }


def _normalize_medqa(row: dict[str, Any], index: int) -> dict[str, Any]:
    return {
        "id": f"medqa-{index}",
        "question": row.get("question"),
        "options": row.get("options"),
        "answer": row.get("answer"),
        "answer_idx": row.get("answer_idx"),
        "meta_info": row.get("meta_info"),
    }


NORMALIZERS: dict[str, Callable[[dict[str, Any], int], dict[str, Any]]] = {
    "pubmedqa": _normalize_pubmedqa,
    "medmcqa": _normalize_medmcqa,
    "medqa_usmle": _normalize_medqa,
}


def fetch_spec(spec: dict[str, Any], limit: int, output: Path) -> dict[str, Any]:
    from datasets import load_dataset

    dataset_id = spec["dataset"]
    loaded = load_dataset(
        spec["hf_name"],
        spec["hf_config"],
        split=f"{spec['split']}[:{limit}]",
    )
    normalize = NORMALIZERS[dataset_id]
    records = [
        normalize(dict(row), index)
        for index, row in enumerate(loaded, start=1)
    ]
    path = output / f"{dataset_id}.jsonl"
    payload = "\n".join(
        json.dumps(record, ensure_ascii=False) for record in records
    ) + "\n"
    path.write_text(payload, encoding="utf-8")
    return {
        "dataset": dataset_id,
        "status": "OK",
        "hf_name": spec["hf_name"],
        "hf_config": spec["hf_config"],
        "split": spec["split"],
        "rows": len(records),
        "file": path.relative_to(PROJECT_ROOT).as_posix(),
        "sha256": hashlib.sha256(payload.encode("utf-8")).hexdigest(),
        "url": spec["url"],
        "license": spec["license"],
        "purpose": spec["purpose"],
        "note": "Evaluation only; never add to the RAG manifest or vector store.",
    }


def skipped_bioasq() -> dict[str, Any]:
    return {
        "dataset": "bioasq",
        "status": "SKIPPED",
        "hf_name": None,
        "split": None,
        "rows": 0,
        "file": None,
        "sha256": None,
        "url": "http://bioasq.org",
        "license": "BioASQ terms; registration required",
        "purpose": "Biomedical QA benchmark reference",
        "note": "SKIPPED: BioASQ requires registration/login; no account was used.",
    }


def run(limit: int, output: Path) -> list[dict[str, Any]]:
    output.mkdir(parents=True, exist_ok=True)
    results: list[dict[str, Any]] = []
    for spec in SPECS:
        try:
            results.append(fetch_spec(spec, limit, output))
        except Exception as exc:  # one dataset must not abort the others
            results.append(
                {
                    "dataset": spec["dataset"],
                    "status": "FAILED",
                    "hf_name": spec["hf_name"],
                    "split": spec["split"],
                    "rows": 0,
                    "file": None,
                    "sha256": None,
                    "url": spec["url"],
                    "license": spec["license"],
                    "purpose": spec["purpose"],
                    "note": f"{type(exc).__name__}: {str(exc)[:300]}",
                }
            )
    results.append(skipped_bioasq())
    manifest = {
        "fetched_at_utc": datetime.now(timezone.utc).isoformat(),
        "limit_per_dataset": limit,
        "purpose": "Public evaluation subsets; NOT part of the knowledge base.",
        "sources": results,
    }
    (output / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, default=200, help="Rows per dataset.")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args(argv)
    if args.limit < 1 or args.limit > 1000:
        parser.error("--limit must be between 1 and 1000")

    results = run(args.limit, args.output)
    print(f"{'dataset':<14} {'status':<8} {'rows':>5}  note")
    for result in results:
        note = result["note"]
        print(f"{result['dataset']:<14} {result['status']:<8} {result['rows']:>5}  {note}")
    print(f"\nManifest: {(args.output / 'manifest.json').as_posix()}")
    return 0 if any(result["status"] == "OK" for result in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
