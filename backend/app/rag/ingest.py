"""Build chunks/registry/extract report and (optionally) index them in Chroma."""

from __future__ import annotations

import argparse
import csv
import json
import random
import statistics
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.rag.chunker import build_chunks
from app.rag.config import (
    CHUNKS_PATH,
    DOCUMENTS_PATH,
    EXTRACT_REPORT_PATH,
    PROCESSED_DIR,
    ensure_directories,
)
from app.rag.pdf_extract import ExtractedPdf, discover_pdfs, extract_pdf

REPORT_FIELDS = ("doc_id", "rel_path", "pages", "pages_with_text", "chars", "warnings")
REGISTRY_FIELDS = (
    "doc_id",
    "rel_path",
    "sha256",
    "pages",
    "n_chunks",
    "chars",
    "status",
    "processed_at",
    "print_html",
)


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    rows = []
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def _write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")


def _write_report(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=REPORT_FIELDS)
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in REPORT_FIELDS})


def _chunk_ids_by_doc(chunks: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    result: dict[str, list[dict[str, Any]]] = {}
    for chunk in chunks:
        result.setdefault(str(chunk["doc_id"]), []).append(chunk)
    for doc_chunks in result.values():
        doc_chunks.sort(key=lambda item: int(item["chunk_index"]))
    return result


def _already_indexed(doc_id: str, chunk_ids: list[str]) -> bool:
    from app.rag.vectorstore import get_chroma_collection

    collection = get_chroma_collection()
    payload = collection.get(where={"doc_id": doc_id}, include=[])
    return set(payload.get("ids") or []) == set(chunk_ids)


def _print_samples(
    docs: dict[str, ExtractedPdf],
    chunks_by_doc: dict[str, list[dict[str, Any]]],
) -> None:
    rng = random.Random(42)
    chosen: list[tuple[str, dict[str, Any]]] = []
    for language in ("en", "vi"):
        candidates = [
            (doc_id, chunk)
            for doc_id, doc_chunks in chunks_by_doc.items()
            for chunk in doc_chunks
            if docs[doc_id].language == language and len(chunk["text"]) > 300
        ]
        if candidates:
            chosen.append(rng.choice(candidates))
    html_candidates = [
        (doc_id, chunk)
        for doc_id, doc_chunks in chunks_by_doc.items()
        for chunk in doc_chunks
        if docs[doc_id].print_html and len(chunk["text"]) > 300
    ]
    if html_candidates:
        chosen.append(rng.choice(html_candidates))
    print("\n--- SAMPLE CHUNKS (manual sanity check) ---")
    seen: set[str] = set()
    for doc_id, chunk in chosen:
        if chunk["chunk_id"] in seen:
            continue
        seen.add(chunk["chunk_id"])
        doc = docs[doc_id]
        print(
            f"[{doc.language}] {chunk['citation'] if 'citation' in chunk else doc.rel_path} "
            f"p.{chunk['page_start']}-{chunk['page_end']} chars={chunk['char_count']}"
        )
        print(f"  source_url={chunk['source_url']}")
        print(f"  {chunk['text'][:500].replace(chr(10), ' ')}")
        print()


def run_ingest(*, embed: bool = True, force: bool = False) -> dict[str, Any]:
    ensure_directories()
    existing_chunks = _chunk_ids_by_doc(_read_jsonl(CHUNKS_PATH))
    existing_registry = {row["rel_path"]: row for row in _read_jsonl(DOCUMENTS_PATH)}
    paths = discover_pdfs()
    print(f"Discovered {len(paths)} PDFs below data/")

    chunks_by_doc: dict[str, list[dict[str, Any]]] = {}
    registry_rows: list[dict[str, Any]] = []
    report_rows: list[dict[str, Any]] = []
    docs: dict[str, ExtractedPdf] = {}
    processed_at = datetime.now(timezone.utc).isoformat()

    for number, path in enumerate(paths, start=1):
        doc = extract_pdf(path)
        docs[doc.doc_id] = doc
        warning_text = "; ".join(doc.warnings)
        report_rows.append(
            {
                "doc_id": doc.doc_id,
                "rel_path": doc.rel_path,
                "pages": doc.page_count,
                "pages_with_text": doc.pages_with_text,
                "chars": doc.chars,
                "warnings": warning_text,
            }
        )
        if doc.error:
            print(f"[{number}/{len(paths)}] ERROR {doc.rel_path}: {doc.error}")
            registry_rows.append(
                {
                    "doc_id": doc.doc_id,
                    "rel_path": doc.rel_path,
                    "sha256": doc.sha256,
                    "pages": doc.page_count,
                    "n_chunks": 0,
                    "chars": doc.chars,
                    "status": "error",
                    "processed_at": processed_at,
                    "print_html": False,
                }
            )
            continue

        previous = existing_registry.get(doc.rel_path)
        reusable = (
            not force
            and previous is not None
            and previous.get("doc_id") == doc.doc_id
            and previous.get("sha256") == doc.sha256
            and previous.get("status") == "ok"
            and doc.doc_id in existing_chunks
        )
        if reusable:
            chunks = existing_chunks[doc.doc_id]
        else:
            chunks = build_chunks(doc)
        chunks_by_doc[doc.doc_id] = chunks
        status = "ok" if chunks else "no_text"
        registry_rows.append(
            {
                "doc_id": doc.doc_id,
                "rel_path": doc.rel_path,
                "sha256": doc.sha256,
                "pages": doc.page_count,
                "n_chunks": len(chunks),
                "chars": doc.chars,
                "status": status,
                "processed_at": processed_at,
                "print_html": doc.print_html,
            }
        )
        print(
            f"[{number}/{len(paths)}] {doc.rel_path}: "
            f"{doc.page_count} pages, {len(chunks)} chunks"
            + (" (reused)" if reusable else "")
        )

    # Drop chunks/registry entries for PDFs that no longer exist or changed doc_id.
    valid_rel_paths = {row["rel_path"] for row in registry_rows}
    for rel_path in list(existing_registry):
        if rel_path not in valid_rel_paths:
            old = existing_registry.pop(rel_path)
            chunks_by_doc.pop(old.get("doc_id", ""), None)
    valid_doc_ids = {row["doc_id"] for row in registry_rows if row["status"] in {"ok", "no_text"}}
    for doc_id in list(chunks_by_doc):
        if doc_id not in valid_doc_ids:
            chunks_by_doc.pop(doc_id, None)

    all_chunks = sorted(
        (chunk for doc_chunks in chunks_by_doc.values() for chunk in doc_chunks),
        key=lambda item: (str(item["rel_path"]), int(item["chunk_index"])),
    )
    registry_rows.sort(key=lambda row: str(row["rel_path"]))
    report_rows.sort(key=lambda row: str(row["rel_path"]))

    _write_jsonl(CHUNKS_PATH, all_chunks)
    _write_jsonl(DOCUMENTS_PATH, registry_rows)
    _write_report(EXTRACT_REPORT_PATH, report_rows)

    lengths = [int(chunk["char_count"]) for chunk in all_chunks]
    by_language = Counter(str(chunk["language"]) for chunk in all_chunks)
    errors = [row for row in report_rows if any("error" in str(row["warnings"]).lower() for _ in [0])]
    print("\n--- INGEST STATISTICS ---")
    print(f"documents: {len(registry_rows)} (errors: {len(errors)})")
    print(f"chunks: {len(all_chunks)}")
    if lengths:
        sorted_lengths = sorted(lengths)
        p95 = sorted_lengths[min(len(sorted_lengths) - 1, int(len(sorted_lengths) * 0.95))]
        print(
            "chunk length: "
            f"min={min(lengths)} median={int(statistics.median(lengths))} "
            f"p95={p95} max={max(lengths)}"
        )
    print("chunks by language: " + ", ".join(f"{key}={value}" for key, value in sorted(by_language.items())))
    _print_samples(docs, chunks_by_doc)

    indexed = 0
    if embed:
        from app.rag.vectorstore import collection_count, index_documents

        before = collection_count()
        to_index: list[tuple[ExtractedPdf, list[dict[str, Any]]]] = []
        for row in registry_rows:
            if row["status"] != "ok" or not row["n_chunks"]:
                continue
            doc_id = str(row["doc_id"])
            chunk_ids = [str(chunk["chunk_id"]) for chunk in chunks_by_doc.get(doc_id, [])]
            if chunk_ids and not _already_indexed(doc_id, chunk_ids):
                to_index.append((docs[doc_id], chunks_by_doc[doc_id]))
        print(f"\nChroma before: {before}; documents needing indexing: {len(to_index)}")
        index_documents(to_index, valid_doc_ids={str(row["doc_id"]) for row in registry_rows if row["status"] == "ok"})
        after = collection_count()
        print(f"Chroma after: {after}")
        indexed = len(to_index)
        if after != len(all_chunks):
            raise RuntimeError(
                f"Chroma count {after} does not match chunks.jsonl {len(all_chunks)}"
            )
        _sync_document_catalog(registry_rows, docs)

    return {
        "documents": len(registry_rows),
        "errors": len(errors),
        "chunks": len(all_chunks),
        "chunks_by_language": dict(by_language),
        "indexed_documents": indexed,
        "lengths": lengths,
    }


def _sync_document_catalog(
    registry_rows: list[dict[str, Any]],
    documents: dict[str, ExtractedPdf],
) -> None:
    from app.core.config import Settings
    from app.services.application_database import ApplicationDatabase

    settings = Settings(_env_file=Path(__file__).resolve().parents[3] / ".env")
    catalog = []
    for row in registry_rows:
        document = documents[str(row["doc_id"])]
        metadata = document.metadata
        catalog.append(
            {
                "document_id": document.doc_id,
                "title": document.title,
                "relative_path": document.rel_path,
                "source_url": metadata.get("SourceURL") or None,
                "document_type": document.doctype,
                "publisher": metadata.get("Author") or None,
                "language": document.language,
                "topic": document.topic,
                "status": str(row["status"]),
                "page_count": document.page_count,
            }
        )
    ApplicationDatabase(settings.application_database_path).sync_documents(catalog)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build the PDF knowledge corpus")
    parser.add_argument(
        "--no-embed",
        action="store_true",
        help="Only write chunks.jsonl/documents.jsonl/extract_report.csv",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Re-extract and re-chunk every PDF instead of reusing cached chunks",
    )
    args = parser.parse_args(argv)
    try:
        run_ingest(embed=not args.no_embed, force=args.force)
    except Exception as exc:
        print(f"INGEST FAILED: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
