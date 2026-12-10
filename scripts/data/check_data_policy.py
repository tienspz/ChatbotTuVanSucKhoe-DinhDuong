"""Enforce that ``data/`` contains PDF source files only.

The project treats PDFs as the single source of truth for the RAG corpus. Every
other artifact (legacy text captures, manifests, derived JSONL/SQLite files,
vector indexes, evaluation fixtures) lives under ``artifacts/`` or ``eval/``.

This check is intentionally dependency-free so it can run in CI or a pre-commit
hook without loading the backend stack.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATA_ROOT = PROJECT_ROOT / "data"


def find_non_pdf_files(data_root: Path = DATA_ROOT) -> list[Path]:
    """Return every non-PDF file under ``data_root`` (empty when compliant)."""

    if not data_root.exists():
        return []
    return sorted(
        path
        for path in data_root.rglob("*")
        if path.is_file() and path.suffix.lower() != ".pdf"
    )


def check_data_policy(data_root: Path = DATA_ROOT) -> tuple[bool, list[str]]:
    violations = [
        path.relative_to(data_root).as_posix() for path in find_non_pdf_files(data_root)
    ]
    return not violations, violations


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--data-root",
        type=Path,
        default=DATA_ROOT,
        help="Directory to check (defaults to the project data/ directory).",
    )
    args = parser.parse_args(argv)

    compliant, violations = check_data_policy(args.data_root)
    if not compliant:
        print("Non-PDF files found under data/:")
        for violation in violations:
            print(f"  - {violation}")
        print(
            "Move them to artifacts/ingestion_data/, artifacts/structured_data/, "
            "artifacts/eval_results/ or eval/ instead of keeping them in data/."
        )
        return 1

    pdf_count = sum(
        1 for path in args.data_root.rglob("*") if path.is_file()
    ) if args.data_root.exists() else 0
    print(f"OK: {pdf_count} PDF files, no non-PDF files under {args.data_root}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
