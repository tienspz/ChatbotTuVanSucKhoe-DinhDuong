"""Read-only evidence collection for the Week 14 acceptance audit.

Checks the PDF corpus, the processed chunk files, the Chroma collection and the
evaluation datasets. Writes one JSON file. It never writes to ``data/`` and
never changes the collection.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT / "backend"))
sys.path.insert(0, str(PROJECT_ROOT))

PROCESSED = PROJECT_ROOT / "artifacts" / "vector_store" / "processed"
DATA_DIR = PROJECT_ROOT / "data"
OUTPUT = PROJECT_ROOT / "artifacts" / "audit" / "week14_data_audit.json"

REQUIRED_CHUNK_KEYS = (
    "chunk_id",
    "doc_id",
    "text",
    "page_start",
    "page_end",
    "token_count",
    "year",
    "issuer",
    "provenance_type",
    "segment_language",
    "has_table",
    "sha256",
)
MAX_TOKENS = 512


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _read_jsonl(path: Path) -> list[dict]:
    rows: list[dict] = []
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                rows.append(json.loads(line))
    return rows


def _git(*args: str) -> str:
    return subprocess.run(
        ["git", *args],
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
        check=False,
    ).stdout.strip()


def audit_corpus() -> dict:
    chunks = _read_jsonl(PROCESSED / "chunks.jsonl")
    documents = _read_jsonl(PROCESSED / "documents.jsonl")

    token_counts = [int(item.get("token_count", -1)) for item in chunks]
    missing_keys: Counter[str] = Counter()
    for item in chunks:
        for key in REQUIRED_CHUNK_KEYS:
            if item.get(key) in (None, ""):
                missing_keys[key] += 1

    page_ok = 0
    for item in chunks:
        try:
            page_ok += int(item["page_start"]) <= int(item["page_end"])
        except (KeyError, TypeError, ValueError):
            pass

    doc_ids = {item["doc_id"] for item in documents}
    chunk_doc_ids = {item["doc_id"] for item in chunks}
    page_ranges: dict[str, tuple[int, int]] = {}
    for item in documents:
        pages = item.get("pages")
        if isinstance(pages, (int, float)):
            page_ranges[item["doc_id"]] = (1, int(pages))
        elif isinstance(pages, list) and pages:
            page_ranges[item["doc_id"]] = (int(pages[0]), int(pages[-1]))

    bad_pages = sum(
        1
        for item in chunks
        if item["doc_id"] in page_ranges
        and not (
            page_ranges[item["doc_id"]][0]
            <= int(item["page_start"])
            <= int(item["page_end"])
            <= page_ranges[item["doc_id"]][1]
        )
    )

    return {
        "chunk_rows": len(chunks),
        "document_rows": len(documents),
        "distinct_doc_ids_in_chunks": len(chunk_doc_ids),
        "doc_ids_without_chunks": sorted(doc_ids - chunk_doc_ids),
        "chunk_doc_ids_without_document": sorted(chunk_doc_ids - doc_ids),
        "token_count_min": min(token_counts) if token_counts else None,
        "token_count_max": max(token_counts) if token_counts else None,
        "chunks_over_512": sum(1 for value in token_counts if value > MAX_TOKENS),
        "chunks_at_or_below_480": sum(1 for value in token_counts if value <= 480),
        "missing_metadata_counts": dict(sorted(missing_keys.items())),
        "page_start_gt_page_end": len(chunks) - page_ok,
        "chunks_outside_document_page_range": bad_pages,
        "provenance_counts": dict(
            sorted(Counter(item.get("provenance_type") for item in chunks).items())
        ),
        "language_counts": dict(
            sorted(Counter(item.get("segment_language") for item in chunks).items())
        ),
        "has_table_chunks": sum(bool(item.get("has_table")) for item in chunks),
    }


def audit_pdfs(documents: list[dict]) -> dict:
    pdfs = sorted(path for path in DATA_DIR.rglob("*.pdf") if path.is_file())
    hashes = {str(path.relative_to(PROJECT_ROOT)).replace("\\", "/"): _sha256(path) for path in pdfs}
    indexed_hashes = {item["sha256"] for item in documents if item.get("sha256")}
    hashes_matched = sum(1 for value in hashes.values() if value in indexed_hashes)
    git_status = _git("status", "--porcelain", "--", "data")
    return {
        "pdf_files_on_disk": len(pdfs),
        "pdf_hashes_indexed_exact_match": hashes_matched,
        "data_dir_git_status": git_status or "clean",
        "sample_hashes": dict(list(hashes.items())[:3]),
    }


def audit_collection() -> dict:
    from app.rag import config as rag_config
    from app.rag import vectorstore

    try:
        collection = vectorstore.get_chroma_collection()
        count = int(collection.count())
        metadata = dict(collection.metadata or {})
        sample = collection.get(limit=1, include=["metadatas"])
        sample_meta = (sample.get("metadatas") or [{}])[0] or {}
        return {
            "ok": True,
            "collection_name": rag_config.COLLECTION_NAME,
            "embedding_model_on_disk": metadata.get("embedding_model"),
            "configured_embed_model": rag_config.EMBED_MODEL,
            "count": count,
            "sample_metadata_keys": sorted(sample_meta.keys()),
        }
    except Exception as exc:  # report, do not hide
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}


def audit_datasets() -> dict:
    from scripts.data.validate_eval_dataset import validate

    problems = validate()
    summary: dict[str, dict] = {}
    for name in (
        "retrieval_questions_dev.json",
        "retrieval_questions.json",
        "answer_questions.json",
        "e2e_demo_questions.json",
        "routing_questions.json",
    ):
        path = PROJECT_ROOT / "eval" / name
        if not path.is_file():
            summary[name] = {"exists": False}
            continue
        rows = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(rows, dict):
            rows = rows.get("questions", [])
        answerable = sum(1 for row in rows if row.get("answerable", True))
        summary[name] = {
            "exists": True,
            "count": len(rows),
            "answerable": answerable,
            "unanswerable": len(rows) - answerable,
            "sha256": _sha256(path),
        }
    return {"problems": problems, "datasets": summary}


def main() -> int:
    documents = _read_jsonl(PROCESSED / "documents.jsonl")
    payload = {
        "generated_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "git_head": _git("rev-parse", "HEAD"),
        "git_dirty_paths": _git("status", "--porcelain").splitlines(),
        "corpus": audit_corpus(),
        "pdfs": audit_pdfs(documents),
        "collection": audit_collection(),
        "datasets": audit_datasets(),
    }
    payload["checks"] = {
        "no_chunk_over_512": payload["corpus"]["chunks_over_512"] == 0,
        "metadata_complete": not payload["corpus"]["missing_metadata_counts"],
        "vector_count_equals_chunks": (
            payload["collection"].get("ok")
            and payload["collection"]["count"] == payload["corpus"]["chunk_rows"]
        ),
        "collection_uses_e5": payload["collection"].get("embedding_model_on_disk")
        == "intfloat/multilingual-e5-base",
        "pdf_hashes_match_index": (
            payload["pdfs"]["pdf_files_on_disk"]
            == payload["pdfs"]["pdf_hashes_indexed_exact_match"]
        ),
        "datasets_valid": not payload["datasets"]["problems"],
        "data_dir_untouched": payload["pdfs"]["data_dir_git_status"] == "clean",
    }
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(payload["checks"], ensure_ascii=False, indent=2))
    print(json.dumps(payload["corpus"], ensure_ascii=False, indent=2))
    print(json.dumps(payload["collection"], ensure_ascii=False, indent=2))
    print(f"problems: {payload['datasets']['problems']}")
    print(f"Saved: {OUTPUT.relative_to(PROJECT_ROOT)}")
    return 0 if all(payload["checks"].values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
