"""Run the source ingestion pipeline and update both manifests."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
BACKEND_ROOT = PROJECT_ROOT / "backend"
sys.path.insert(0, str(BACKEND_ROOT))

from app.ingestion.pipeline import IngestionPipeline  # noqa: E402
from app.ingestion.registry import SOURCES  # noqa: E402


def _selection(args: argparse.Namespace) -> list[str]:
    if args.only:
        selected = list(dict.fromkeys(args.only))
    elif args.all or not args.skip:
        selected = [source.source_id for source in SOURCES if source.enabled]
    else:
        selected = [source.source_id for source in SOURCES if source.enabled]
    skipped = set(args.skip or ())
    return [source_id for source_id in selected if source_id not in skipped]


def _print_report(report, *, strict: bool) -> int:
    print()
    print(f"{'source':24} {'status':8} {'docs':>5} {'records':>8} {'bytes':>10}  note")
    print("-" * 110)
    for row in report.rows:
        note = row.note.replace("\n", " ")[:70]
        print(
            f"{row.source_id:24} {str(row.status):8} {row.documents:5d} "
            f"{row.records:8d} {row.bytes_written:10d}  {note}"
        )
    print("-" * 110)
    if report.merge is not None:
        print(
            f"Runtime manifest: +{report.merge.added} generated entries, "
            f"-{report.merge.removed} replaced, "
            f"{report.merge.total_generated} generated total"
        )
    else:
        print("Runtime manifest: not updated (--no-merge or no new documents)")
    print(f"Source manifest: {report.manifest_path}")

    if report.failures:
        print(f"Failed sources: {', '.join(report.failures)}")
        if strict:
            return 2
    else:
        print("All selected sources completed without failure.")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--all", action="store_true", help="Run every enabled source")
    parser.add_argument(
        "--only",
        action="append",
        metavar="SOURCE_ID",
        help="Run only this source (repeatable; may include disabled sources)",
    )
    parser.add_argument(
        "--skip",
        action="append",
        metavar="SOURCE_ID",
        help="Skip this source (repeatable)",
    )
    parser.add_argument(
        "--resume",
        action="store_true",
        help="Reuse previous OK artifacts when the processed JSONL exists",
    )
    parser.add_argument(
        "--no-merge",
        action="store_true",
        help="Update the legacy source manifest only; do not touch the runtime manifest",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit with status 2 when any selected source fails",
    )
    args = parser.parse_args(argv)

    source_ids = _selection(args)
    if not source_ids:
        print("No sources selected.", file=sys.stderr)
        return 1

    try:
        with IngestionPipeline() as pipeline:
            report = pipeline.run(
                source_ids,
                resume=args.resume,
                merge=not args.no_merge,
            )
    except Exception as exc:
        print(f"Ingestion pipeline error: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1

    return _print_report(report, strict=args.strict)


if __name__ == "__main__":
    raise SystemExit(main())
