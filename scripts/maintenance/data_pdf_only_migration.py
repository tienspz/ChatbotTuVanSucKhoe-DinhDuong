"""Move every non-PDF file out of ``data/`` without losing data.

The migration is idempotent and ledger-backed:

* ``--dry-run`` prints the planned moves and writes an inventory report.
* ``--apply`` moves files, removes empty legacy directories, writes a SHA-256
  ledger, and verifies that ``data/`` contains only PDFs.

No file is deleted permanently. Source and derived ingestion files are
relocated to ``artifacts/ingestion_data/``, structured datasets and manifests
to ``artifacts/structured_data/``, and legacy Chroma indexes to
``artifacts/vector_store_legacy/``. Evaluation questions move to ``eval/`` and
results to ``artifacts/eval_results/``.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATA_ROOT = PROJECT_ROOT / "data"
INGESTION_ROOT = PROJECT_ROOT / "artifacts" / "ingestion_data"
STRUCTURED_ROOT = PROJECT_ROOT / "artifacts" / "structured_data"
EVAL_ROOT = PROJECT_ROOT / "eval"
RESULTS_ROOT = PROJECT_ROOT / "artifacts" / "eval_results"
LEDGER_PATH = INGESTION_ROOT / "migration_ledger.json"
INVENTORY_PATH = (
    PROJECT_ROOT / "artifacts" / "reports" / "data_pdf_only_inventory.json"
)


@dataclass(frozen=True)
class Move:
    source: Path
    target: Path
    policy: str


MOVES: tuple[Move, ...] = (
    Move(
        DATA_ROOT / "raw" / "health-nutrition" / "documents",
        INGESTION_ROOT / "raw" / "health-nutrition" / "documents",
        "legacy-source",
    ),
    Move(
        DATA_ROOT / "raw" / "health-nutrition" / "data",
        STRUCTURED_ROOT / "raw" / "health-nutrition" / "data",
        "structured-source",
    ),
    Move(
        DATA_ROOT / "raw" / "ingested",
        INGESTION_ROOT / "raw" / "ingested",
        "legacy-source",
    ),
    Move(
        DATA_ROOT / "raw" / "medlineplus" / "pdf" / "manifest.csv",
        INGESTION_ROOT / "raw" / "medlineplus" / "manifest.csv",
        "legacy-source",
    ),
    Move(
        DATA_ROOT / "raw" / "medlineplus" / "medlineplus_food_nutrition_urls.csv",
        INGESTION_ROOT / "raw" / "medlineplus" / "medlineplus_food_nutrition_urls.csv",
        "legacy-source",
    ),
    Move(
        DATA_ROOT / "processed",
        INGESTION_ROOT / "processed",
        "derived-artifact",
    ),
    Move(
        DATA_ROOT / "manifests",
        STRUCTURED_ROOT / "manifests",
        "structured-manifest",
    ),
    Move(
        DATA_ROOT / "manifest.json",
        STRUCTURED_ROOT / "manifest.json",
        "structured-manifest",
    ),
    Move(
        DATA_ROOT / "vector_store",
        PROJECT_ROOT / "artifacts" / "vector_store_legacy",
        "derived-artifact",
    ),
    Move(
        DATA_ROOT / "eval" / "public",
        EVAL_ROOT / "public",
        "eval-fixture",
    ),
    Move(
        DATA_ROOT / "eval" / "vietnamese_nutrition_qa.jsonl",
        EVAL_ROOT / "vietnamese_nutrition_qa.jsonl",
        "eval-fixture",
    ),
    Move(
        DATA_ROOT / "evaluation" / "answer_questions.json",
        EVAL_ROOT / "answer_questions.json",
        "eval-fixture",
    ),
    Move(
        DATA_ROOT / "evaluation" / "e2e_demo_questions.json",
        EVAL_ROOT / "e2e_demo_questions.json",
        "eval-fixture",
    ),
    Move(
        DATA_ROOT / "evaluation" / "generation_questions_phase47.json",
        EVAL_ROOT / "generation_questions_phase47.json",
        "eval-fixture",
    ),
    Move(
        DATA_ROOT / "evaluation" / "generation_questions_phase48.json",
        EVAL_ROOT / "generation_questions_phase48.json",
        "eval-fixture",
    ),
    Move(
        DATA_ROOT / "evaluation" / "retrieval_questions.json",
        EVAL_ROOT / "retrieval_questions.json",
        "eval-fixture",
    ),
    Move(
        DATA_ROOT / "evaluation" / "routing_questions.json",
        EVAL_ROOT / "routing_questions.json",
        "eval-fixture",
    ),
    Move(
        DATA_ROOT / "evaluation" / "results",
        RESULTS_ROOT,
        "eval-result",
    ),
)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _source_files(move: Move) -> list[Path]:
    if move.source.is_file():
        return [move.source]
    if move.source.is_dir():
        return sorted(path for path in move.source.rglob("*") if path.is_file())
    return []


def _target_for(move: Move, source_file: Path) -> Path:
    if move.source.is_file():
        return move.target
    return move.target / source_file.relative_to(move.source)


def _target_files(move: Move) -> list[Path]:
    if move.target.is_file():
        return [move.target]
    if move.target.is_dir():
        return sorted(path for path in move.target.rglob("*") if path.is_file())
    return []


def _plan() -> tuple[list[dict[str, object]], list[str]]:
    entries: list[dict[str, object]] = []
    errors: list[str] = []
    for move in MOVES:
        source_files = _source_files(move)
        if not source_files:
            for target_file in _target_files(move):
                entries.append(
                    {
                        "source": "(already moved)",
                        "target": target_file.relative_to(PROJECT_ROOT).as_posix(),
                        "policy": move.policy,
                        "size_bytes": target_file.stat().st_size,
                        "sha256": sha256_file(target_file),
                        "status": "already_moved",
                    }
                )
            continue
        for source_file in source_files:
            target_file = _target_for(move, source_file)
            source_hash = sha256_file(source_file)
            entry: dict[str, object] = {
                "source": source_file.relative_to(PROJECT_ROOT).as_posix(),
                "target": target_file.relative_to(PROJECT_ROOT).as_posix(),
                "policy": move.policy,
                "size_bytes": source_file.stat().st_size,
                "sha256": source_hash,
                "status": "planned",
            }
            if target_file.exists():
                target_hash = sha256_file(target_file)
                if target_hash == source_hash:
                    entry["status"] = "already_moved"
                else:
                    entry["status"] = "conflict"
                    errors.append(
                        f"Target exists with different content: {target_file}"
                    )
            entries.append(entry)
    return entries, errors


def _write_inventory(entries: list[dict[str, object]]) -> None:
    payload = {
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "data_root": str(DATA_ROOT),
        "total_files": len(entries),
        "by_policy": _count_by(entries, "policy"),
        "by_extension": _count_by(
            [
                {**entry, "extension": Path(str(entry["source"])).suffix.lower() or "(none)"}
                for entry in entries
            ],
            "extension",
        ),
        "files": entries,
    }
    INVENTORY_PATH.parent.mkdir(parents=True, exist_ok=True)
    INVENTORY_PATH.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def _count_by(entries: list[dict[str, object]], key: str) -> dict[str, int]:
    counts: dict[str, int] = {}
    for entry in entries:
        value = str(entry[key])
        counts[value] = counts.get(value, 0) + 1
    return dict(sorted(counts.items()))


def _apply(entries: list[dict[str, object]]) -> list[dict[str, object]]:
    for entry in entries:
        if entry["status"] in {"already_moved"}:
            continue
        if entry["status"] != "planned":
            raise RuntimeError(f"Cannot apply entry with status {entry['status']}: {entry}")
        source = PROJECT_ROOT / str(entry["source"])
        target = PROJECT_ROOT / str(entry["target"])
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(source), str(target))
        entry["status"] = "moved"

    for move in MOVES:
        if not move.source.is_dir():
            continue
        for directory in sorted(move.source.rglob("*"), reverse=True):
            if directory.is_dir() and not any(directory.iterdir()):
                directory.rmdir()
        if move.source.is_dir() and not any(move.source.iterdir()):
            move.source.rmdir()
    return entries


def _remove_empty_data_dirs() -> list[str]:
    removed: list[str] = []
    for directory in sorted(DATA_ROOT.rglob("*"), reverse=True):
        if directory.is_dir() and not any(directory.iterdir()):
            directory.rmdir()
            removed.append(directory.relative_to(PROJECT_ROOT).as_posix())
    return removed


def _verify(entries: list[dict[str, object]]) -> list[str]:
    errors: list[str] = []
    for entry in entries:
        target = PROJECT_ROOT / str(entry["target"])
        if not target.is_file():
            errors.append(f"Missing target: {entry['target']}")
            continue
        if sha256_file(target) != entry["sha256"]:
            errors.append(f"SHA-256 mismatch: {entry['target']}")
    non_pdf = [
        path.relative_to(PROJECT_ROOT).as_posix()
        for path in DATA_ROOT.rglob("*")
        if path.is_file() and path.suffix.lower() != ".pdf"
    ]
    errors.extend(f"Non-PDF remains in data/: {path}" for path in sorted(non_pdf))
    return errors


def _write_ledger(entries: list[dict[str, object]], removed_dirs: list[str]) -> None:
    payload = {
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "data_root": str(DATA_ROOT),
        "total_files": len(entries),
        "by_policy": _count_by(entries, "policy"),
        "removed_empty_directories": removed_dirs,
        "files": entries,
    }
    LEDGER_PATH.parent.mkdir(parents=True, exist_ok=True)
    LEDGER_PATH.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Perform the moves. Without this flag the command is a dry run.",
    )
    args = parser.parse_args(argv)

    entries, errors = _plan()
    _write_inventory(entries)
    if errors:
        for error in errors:
            print(f"ERROR: {error}")
        return 1

    print(f"Files to move: {len(entries)}")
    for policy, count in _count_by(entries, "policy").items():
        print(f"  {policy}: {count}")

    if not args.apply:
        print("Dry run only. Re-run with --apply to move files.")
        return 0

    entries = _apply(entries)
    removed_dirs = _remove_empty_data_dirs()
    verification_errors = _verify(entries)
    _write_ledger(entries, removed_dirs)
    if verification_errors:
        for error in verification_errors:
            print(f"ERROR: {error}")
        return 1

    print(f"Moved: {sum(1 for entry in entries if entry['status'] == 'moved')}")
    print(f"Already moved: {sum(1 for entry in entries if entry['status'] == 'already_moved')}")
    print(f"Empty directories removed: {len(removed_dirs)}")
    print(f"Ledger: {LEDGER_PATH.relative_to(PROJECT_ROOT)}")
    print("data/ contains only PDF files.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
