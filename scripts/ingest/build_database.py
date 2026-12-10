"""Rebuild the read-only SQLite food database from the manifest-backed CSV and USDA JSONL."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
BACKEND_ROOT = PROJECT_ROOT / "backend"
sys.path.insert(0, str(BACKEND_ROOT))

from app.ingestion.paths import IngestionPaths  # noqa: E402
from app.services.structured.database import rebuild_database  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--database",
        type=Path,
        default=None,
        help="Destination SQLite file (default: artifacts/structured_data/processed/structured/health_nutrition.sqlite3)",
    )
    args = parser.parse_args(argv)
    database_path = args.database or (
        PROJECT_ROOT
        / "artifacts"
        / "structured_data"
        / "processed"
        / "structured"
        / "health_nutrition.sqlite3"
    )

    try:
        report = rebuild_database(
            IngestionPaths.from_root(PROJECT_ROOT),
            database_path=database_path,
        )
    except Exception as exc:
        print(f"Database build failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1

    print(f"Database: {report.database_path}")
    print(f"Sources: {report.sources}")
    print(f"Foods: {report.foods}")
    print(f"Legacy CSV rows: {report.legacy_rows}")
    print(f"USDA rows: {report.usda_rows}")
    print(f"Skipped rows: {report.skipped_rows}")
    print(f"Size: {report.database_path.stat().st_size} bytes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
