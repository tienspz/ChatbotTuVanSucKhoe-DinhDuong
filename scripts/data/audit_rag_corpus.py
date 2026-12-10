"""Audit that every project data file is represented in ChromaDB.

The audit answers three questions in one deterministic pass:

1. are all corpus documents (manifest TXT, catalogued PDFs, structured tables)
   present in the vector collection;
2. does every indexed chunk carry the metadata needed to build a citation;
3. is every PDF under ``data/`` accounted for, so nothing is silently skipped.
"""

from __future__ import annotations

import argparse
import csv
import json
from collections import Counter
from pathlib import Path, PurePosixPath

import chromadb
from chromadb.config import Settings as ChromaSettings
from chromadb.errors import ChromaError

PROJECT_ROOT = Path(__file__).resolve().parents[2]
BACKEND_ROOT = PROJECT_ROOT / "backend"
DATA_ROOT = PROJECT_ROOT / "data"
SOURCE_DATA_ROOT = PROJECT_ROOT / "artifacts/legacy_data"
PDF_ROOT = DATA_ROOT / "raw/medlineplus/pdf"
PDF_MANIFEST_PATH = SOURCE_DATA_ROOT / "raw/medlineplus/manifest.csv"
RUNTIME_MANIFEST_PATH = SOURCE_DATA_ROOT / "manifest.json"
VECTOR_STORE_ROOT = PROJECT_ROOT / "artifacts/vector_store_legacy"

STRUCTURED_DOCUMENT_TYPES = {
    "food_composition_table",
    "bmi_classification_table",
}
REQUIRED_CITATION_FIELDS = ("document_id", "title", "provenance_type")

# ``data/`` is PDF-only after the cleanup. Every path under it must fall into
# exactly one category; a new, unclassified file means the corpus grew without
# the index knowing about it.
DATA_FILE_CATEGORIES: tuple[tuple[str, str], ...] = (
    ("pdf-corpus", "raw/medlineplus/pdf"),
)


def _import_backend() -> None:
    import sys

    if str(BACKEND_ROOT) not in sys.path:
        sys.path.insert(0, str(BACKEND_ROOT))


def _pdf_document_id(filename: str) -> str:
    relative_path = PurePosixPath(filename.replace("\\", "/"))
    return "medlineplus-pdf-" + relative_path.with_suffix("").as_posix().replace("/", "-")


def _categorize(relative_path: str) -> str:
    for category, prefix in DATA_FILE_CATEGORIES:
        if relative_path == prefix or relative_path.startswith(f"{prefix}/"):
            return category
    return "untracked"


def _expected_manifest_documents(loaded_manifest: object) -> dict[str, dict[str, object]]:
    expected: dict[str, dict[str, object]] = {}
    for entry in loaded_manifest.manifest.documents:  # type: ignore[attr-defined]
        if entry.document_type in STRUCTURED_DOCUMENT_TYPES:
            continue
        expected[entry.document_id] = {
            "title": entry.title,
            "source_url": entry.provenance.source_url,
            "requires_page_number": Path(entry.file).suffix.casefold() == ".pdf",
            "kind": "manifest",
        }
    return expected


def _expected_pdf_documents() -> tuple[dict[str, dict[str, object]], list[str], int]:
    expected: dict[str, dict[str, object]] = {}
    catalog_errors: list[str] = []
    if not PDF_MANIFEST_PATH.is_file():
        return expected, [f"missing_pdf_catalog:{PDF_MANIFEST_PATH}"], 0
    with PDF_MANIFEST_PATH.open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    listed_files = {row["filename"] for row in rows}
    actual_files = {
        path.relative_to(PDF_ROOT).as_posix() for path in PDF_ROOT.rglob("*.pdf")
    }
    catalog_errors.extend(
        f"unlisted_pdf:{item}" for item in sorted(actual_files - listed_files)
    )
    catalog_errors.extend(
        f"missing_pdf:{item}" for item in sorted(listed_files - actual_files)
    )
    for row in rows:
        document_id = _pdf_document_id(row["filename"])
        expected[document_id] = {
            "title": f'{row["title"]} (PDF)',
            "source_url": row.get("url") or None,
            "requires_page_number": True,
            "kind": "pdf",
        }
    return expected, catalog_errors, len(rows)


def _expected_structured_documents(loaded_manifest: object, database_path: Path | None):
    from app.services.indexing.structured_corpus import build_structured_chunks

    corpus = build_structured_chunks(loaded_manifest, database_path=database_path)  # type: ignore[arg-type]
    chunks_by_document = Counter(
        chunk.metadata.document_id for chunk in corpus.chunks
    )
    expected: dict[str, dict[str, object]] = {}
    for source in corpus.sources:
        document_id = source["document_id"]
        first_chunk = next(
            chunk
            for chunk in corpus.chunks
            if chunk.metadata.document_id == document_id
        )
        expected[document_id] = {
            "title": first_chunk.metadata.title,
            "source_url": first_chunk.metadata.source_url,
            "requires_page_number": False,
            "kind": "structured",
        }
    return expected, dict(sorted(chunks_by_document.items())), corpus


def _structured_source_ids(database_path: Path | None) -> set[str]:
    if database_path is None or not database_path.is_file():
        return set()
    import sqlite3

    connection = sqlite3.connect(f"file:{database_path.as_posix()}?mode=ro", uri=True)
    try:
        rows = connection.execute("SELECT source_id FROM food_sources").fetchall()
    finally:
        connection.close()
    return {str(row[0]) for row in rows}


def _runtime_manifest_coverage(
    indexed_document_ids: set[str],
    structured_source_ids: set[str],
) -> list[str]:
    """Check every ingested source document recorded in the legacy source manifest."""
    if not RUNTIME_MANIFEST_PATH.is_file():
        return [f"missing_runtime_manifest:{RUNTIME_MANIFEST_PATH}"]
    payload = json.loads(RUNTIME_MANIFEST_PATH.read_text(encoding="utf-8"))
    errors: list[str] = []
    for source in payload.get("sources") or []:
        source_id = source.get("source_id") or "unknown"
        status = str(source.get("trang_thai") or source.get("status") or "")
        documents = [str(item) for item in (source.get("documents") or [])]
        if status.upper() in {"OK", "PARTIAL"} and not documents:
            # A structured-only source is covered by the table index instead.
            if source_id not in structured_source_ids:
                errors.append(f"{source_id}:no_documents")
        missing = sorted(set(documents) - indexed_document_ids)
        errors.extend(f"{source_id}:not_indexed:{item}" for item in missing)
    return errors


def _data_file_coverage() -> tuple[dict[str, int], list[str]]:
    counts: Counter[str] = Counter()
    untracked: list[str] = []
    for path in DATA_ROOT.rglob("*"):
        if not path.is_file():
            continue
        relative_path = path.relative_to(DATA_ROOT).as_posix()
        category = _categorize(relative_path)
        counts[category] += 1
        if category == "untracked":
            untracked.append(relative_path)
    return dict(sorted(counts.items())), sorted(untracked)


def audit_rag_corpus(
    manifest_path: Path,
    vector_store_directory: Path,
    collection_name: str,
    *,
    database_path: Path | None,
) -> dict[str, object]:
    _import_backend()
    from app.services.document.manifest import load_dataset_manifest

    loaded = load_dataset_manifest(manifest_path, data_root=SOURCE_DATA_ROOT)
    expected = _expected_manifest_documents(loaded)
    pdf_expected, catalog_errors, pdf_count = _expected_pdf_documents()
    expected.update(pdf_expected)
    structured_expected, structured_vectors, corpus = _expected_structured_documents(
        loaded, database_path
    )
    expected.update(structured_expected)

    client = chromadb.PersistentClient(
        path=str(vector_store_directory.resolve()),
        settings=ChromaSettings(anonymized_telemetry=False),
    )
    try:
        collection = client.get_or_create_collection(
            name=collection_name,
            configuration={"hnsw": {"space": "cosine"}},
            embedding_function=None,
        )
        stored = collection.get(include=["metadatas"])
    except ChromaError as exc:  # pragma: no cover - defensive for a broken index
        raise SystemExit(f"Could not open Chroma collection '{collection_name}': {exc}")

    metadatas = [item or {} for item in (stored.get("metadatas") or [])]
    counts = Counter(
        str(metadata["document_id"])
        for metadata in metadatas
        if metadata.get("document_id")
    )
    indexed = set(counts)
    expected_ids = set(expected)
    missing = sorted(expected_ids - indexed)
    unexpected = sorted(indexed - expected_ids)

    metadata_errors: list[str] = []
    for metadata in metadatas:
        document_id = str(metadata.get("document_id") or "<no-document-id>")
        for field in REQUIRED_CITATION_FIELDS:
            if not str(metadata.get(field) or "").strip():
                metadata_errors.append(f"{document_id}:{field}")
    for document_id, specification in sorted(expected.items()):
        if document_id not in indexed:
            continue
        document_metadata = [
            metadata
            for metadata in metadatas
            if metadata.get("document_id") == document_id
        ]
        expected_url = specification.get("source_url")
        if expected_url and any(
            metadata.get("source_url") != expected_url
            for metadata in document_metadata
        ):
            metadata_errors.append(f"{document_id}:source_url")
        if specification.get("requires_page_number") and any(
            not isinstance(metadata.get("page_number"), int)
            for metadata in document_metadata
        ):
            metadata_errors.append(f"{document_id}:page_number")

    categories, untracked_files = _data_file_coverage()
    runtime_errors = _runtime_manifest_coverage(
        indexed, _structured_source_ids(database_path)
    )
    unique_metadata_errors = sorted(set(metadata_errors))

    return {
        "manifest_entries": len(loaded.manifest.documents),
        "manifest_rag_documents": len(expected) - len(pdf_expected) - len(structured_expected),
        "catalogued_pdf_files": pdf_count,
        "structured_documents": structured_expected,
        "structured_chunk_count": len(corpus.chunks),
        "structured_database_included": corpus.database_included,
        "expected_rag_documents": len(expected),
        "chroma_vectors": len(metadatas),
        "indexed_document_ids": len(indexed),
        "missing_document_ids": missing,
        "unexpected_document_ids": unexpected,
        "catalog_errors": sorted(set(catalog_errors)),
        "metadata_errors": unique_metadata_errors,
        "runtime_source_errors": sorted(set(runtime_errors)),
        "data_file_categories": categories,
        "untracked_data_files": untracked_files,
        "vectors_by_document": dict(sorted(counts.items())),
        "structured_vectors_by_document": structured_vectors,
        "ok": (
            not missing
            and not unexpected
            and not catalog_errors
            and not unique_metadata_errors
            and not runtime_errors
            and not untracked_files
        ),
    }


def main() -> int:
    _import_backend()
    from app.core.config import load_settings
    from app.services.document.manifest import load_dataset_manifest

    parser = argparse.ArgumentParser(
        description="Check full corpus coverage and citation metadata in Chroma."
    )
    parser.add_argument(
        "--manifest",
        type=Path,
        default=None,
        help="Runtime dataset manifest (defaults to DATASET_MANIFEST_PATH).",
    )
    arguments = parser.parse_args()

    settings = load_settings()
    manifest_path = arguments.manifest or settings.dataset_manifest_path
    load_dataset_manifest(manifest_path, data_root=SOURCE_DATA_ROOT)
    result = audit_rag_corpus(
        manifest_path,
        settings.chroma_persist_directory,
        settings.chroma_collection_name,
        database_path=settings.structured_database_path,
    )
    for key in (
        "manifest_entries",
        "manifest_rag_documents",
        "catalogued_pdf_files",
        "structured_documents",
        "structured_chunk_count",
        "structured_database_included",
        "expected_rag_documents",
        "chroma_vectors",
        "indexed_document_ids",
        "missing_document_ids",
        "unexpected_document_ids",
        "catalog_errors",
        "metadata_errors",
        "runtime_source_errors",
        "data_file_categories",
        "untracked_data_files",
    ):
        print(f"{key}: {result[key]}")
    print(f"ok: {result['ok']}")
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
