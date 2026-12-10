"""Create and verify a timestamped project snapshot before data cleanup.

The snapshot is intentionally written outside ``data/`` so it cannot violate the
PDF-only data policy. It includes source code and the complete ``data/`` tree but
excludes virtual environments, node_modules, caches and generated artifacts.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import tempfile
import zipfile
from datetime import UTC, datetime
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUTPUT = PROJECT_ROOT.parent / (
    f"{PROJECT_ROOT.name}_backup_{datetime.now(UTC):%Y%m%d_%H%M%S}.zip"
)

INCLUDE_PATHS = (
    "data",
    "backend",
    "scripts",
    "config",
    "demo",
    "docs",
    "frontend/src",
    "README.md",
    "requirements.txt",
    "pytest.ini",
    ".env",
    ".env.example",
    ".gitignore",
)
EXCLUDED_PARTS = {
    ".git",
    ".venv",
    "venv",
    "node_modules",
    "__pycache__",
    ".pytest_cache",
    ".pytest_tmp_check",
    ".mypy_cache",
    ".ruff_cache",
    "artifacts",
    "dist",
    "build",
    ".agents",
    ".claude",
    ".opencode",
    ".superpowers",
    ".vibecode",
    ".freebuff",
}


def _iter_files() -> list[Path]:
    files: list[Path] = []
    for relative in INCLUDE_PATHS:
        candidate = PROJECT_ROOT / relative
        if candidate.is_file():
            files.append(candidate)
            continue
        if not candidate.is_dir():
            continue
        for path in candidate.rglob("*"):
            if not path.is_file():
                continue
            if any(part in EXCLUDED_PARTS for part in path.relative_to(PROJECT_ROOT).parts):
                continue
            files.append(path)
    return sorted(set(files))


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def create_snapshot(output: Path) -> dict[str, object]:
    files = _iter_files()
    output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path in files:
            archive.write(path, path.relative_to(PROJECT_ROOT).as_posix())

    with zipfile.ZipFile(output, "r") as archive:
        members = archive.infolist()
        total_uncompressed = sum(member.file_size for member in members)
        data_members = [member for member in members if member.filename.startswith("data/")]
        if len(data_members) != sum(1 for path in files if path.is_relative_to(PROJECT_ROOT / "data")):
            raise RuntimeError("Backup data file count does not match source data file count")

        rng = random.Random(20261030)
        samples = rng.sample(data_members, k=min(3, len(data_members)))
        with tempfile.TemporaryDirectory(prefix="pdf_only_backup_verify_") as temporary:
            sample_report = []
            for member in samples:
                extracted = Path(archive.extract(member, temporary))
                source = PROJECT_ROOT / member.filename
                source_hash = _sha256(source)
                extracted_hash = _sha256(extracted)
                if source_hash != extracted_hash:
                    raise RuntimeError(f"Backup verification failed for {member.filename}")
                sample_report.append(
                    {
                        "path": member.filename,
                        "sha256": source_hash,
                        "verified": True,
                    }
                )

    report = {
        "created_at_utc": datetime.now(UTC).isoformat(),
        "snapshot_path": str(output.resolve()),
        "snapshot_sha256": _sha256(output),
        "snapshot_size_bytes": output.stat().st_size,
        "entry_count": len(members),
        "data_entry_count": len(data_members),
        "total_uncompressed_bytes": total_uncompressed,
        "verified_samples": sample_report,
    }
    report_path = (
        PROJECT_ROOT / "artifacts" / "reports" / "data_pdf_only_backup.json"
    )
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args(argv)

    report = create_snapshot(args.output.resolve())
    print(f"Snapshot: {report['snapshot_path']}")
    print(f"SHA-256: {report['snapshot_sha256']}")
    print(f"Entries: {report['entry_count']} (data: {report['data_entry_count']})")
    print(f"Verified samples: {len(report['verified_samples'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
