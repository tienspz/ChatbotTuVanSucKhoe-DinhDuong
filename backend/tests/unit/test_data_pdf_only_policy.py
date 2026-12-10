"""Guard test: ``data/`` must contain PDF files only."""

from __future__ import annotations

from pathlib import Path

from scripts.data.check_data_policy import check_data_policy, find_non_pdf_files

PROJECT_ROOT = Path(__file__).resolve().parents[3]
DATA_ROOT = PROJECT_ROOT / "data"


def test_data_directory_exists() -> None:
    assert DATA_ROOT.is_dir(), "data/ is missing; PDF corpus must live there"


def test_data_directory_contains_only_pdf_files() -> None:
    compliant, violations = check_data_policy(DATA_ROOT)

    assert compliant, (
        "data/ must contain only PDF files. Move these files to artifacts/ or "
        f"eval/: {violations}"
    )


def test_pdf_corpus_is_not_empty() -> None:
    pdfs = [path for path in DATA_ROOT.rglob("*") if path.is_file()]

    assert pdfs, "data/ has no PDF files"
    assert all(path.suffix.lower() == ".pdf" for path in pdfs)


def test_find_non_pdf_files_detects_txt(tmp_path: Path) -> None:
    (tmp_path / "keep.pdf").write_bytes(b"%PDF-1.4")
    (tmp_path / "stray.txt").write_text("legacy", encoding="utf-8")

    violations = find_non_pdf_files(tmp_path)

    assert [path.name for path in violations] == ["stray.txt"]
