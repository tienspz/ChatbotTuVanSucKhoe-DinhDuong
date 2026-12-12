"""Rebuild the Chroma HNSW graph from vectors already stored in the collection.

An interrupted ingest can leave ``embeddings_queue`` rows or an HNSW segment
that references ids which no longer exist ("Error finding id"). The stored
vectors themselves are still valid, so this script copies
``ids/metadatas/embeddings`` into a brand-new collection — no re-embedding, the
E5 space is untouched — and takes the chunk text from ``chunks.jsonl`` because
fetching stored document blobs is the path that fails on a damaged segment.

The new directory is swapped in only after the count matches; the damaged copy
is kept next to it as ``*.broken``.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT / "backend"))

from app.rag.config import (  # noqa: E402
    CHROMA_DIR,
    COLLECTION_NAME,
    EMBED_MODEL,
    PROCESSED_DIR,
)

BATCH = 500


def _chunk_rows(chunks_path: Path) -> dict[str, tuple[str, dict]]:
    rows: dict[str, tuple[str, dict]] = {}
    for line in chunks_path.read_text(encoding="utf-8-sig").splitlines():
        if line.strip():
            row = json.loads(line)
            metadata = {
                key: value
                for key, value in row.items()
                if key != "text" and isinstance(value, (str, int, float, bool))
            }
            rows[str(row["chunk_id"])] = (str(row.get("text") or ""), metadata)
    return rows


def repair(
    source: Path,
    chunks_path: Path,
    target_name: str = COLLECTION_NAME,
    *,
    chunk_size: int = BATCH,
) -> int:
    import chromadb
    from chromadb.config import Settings as ChromaSettings

    rows = _chunk_rows(chunks_path)
    texts = {chunk_id: value[0] for chunk_id, value in rows.items()}
    staging = source.with_name(source.name + ".rebuilt")
    if staging.exists():
        shutil.rmtree(staging)
    staging.mkdir(parents=True)

    reader_client = chromadb.PersistentClient(
        path=str(source), settings=ChromaSettings(anonymized_telemetry=False)
    )
    reader = reader_client.get_collection(target_name, embedding_function=None)
    total = reader.count()
    print(f"source vectors: {total}", flush=True)

    writer_client = chromadb.PersistentClient(
        path=str(staging), settings=ChromaSettings(anonymized_telemetry=False)
    )
    writer = writer_client.create_collection(
        name=target_name,
        configuration={"hnsw": {"space": "cosine"}},
        embedding_function=None,
        metadata={"embedding_model": EMBED_MODEL},
    )

    copied: list[str] = []
    offset = 0
    while offset < total:
        try:
            payload = reader.get(
                limit=chunk_size, offset=offset, include=["embeddings", "metadatas"]
            )
        except Exception:
            # Corrupted segment tail: skip the page and re-embed it later.
            offset += chunk_size
            print(f"  unreadable page at {offset}, will re-embed", flush=True)
            continue
        ids = payload.get("ids") or []
        if not ids:
            break
        # Metadata comes from ``chunks.jsonl`` (the source of truth), not from
        # the stored payload: an older ingest can leave stale provenance or miss
        # year/has_table/token_count/segment_language even though the vectors and
        # chunk text are correct.
        stored_metadatas = payload.get("metadatas") or [{} for _ in ids]
        writer.add(
            ids=ids,
            documents=[texts.get(chunk_id, "") for chunk_id in ids],
            metadatas=[
                rows[chunk_id][1] if chunk_id in rows else stored
                for chunk_id, stored in zip(ids, stored_metadatas)
            ],
            embeddings=payload.get("embeddings"),
        )
        copied.extend(ids)
        offset += len(ids)
        print(f"  copied {len(copied)}/{total}", flush=True)

    missing = [chunk_id for chunk_id in texts if chunk_id not in set(copied)]
    print(f"re-embedding {len(missing)} unreadable chunks", flush=True)
    if missing:
        from app.rag.vectorstore import encode_passages

        for start in range(0, len(missing), 32):
            batch = missing[start : start + 32]
            vectors = encode_passages([texts[chunk_id] for chunk_id in batch])
            writer.add(
                ids=batch,
                documents=[texts[chunk_id] for chunk_id in batch],
                metadatas=[rows[chunk_id][1] for chunk_id in batch],
                embeddings=vectors,
            )
            print(f"  re-embedded {min(start + 32, len(missing))}/{len(missing)}", flush=True)

    count = writer.count()
    print(f"rebuilt count: {count}", flush=True)
    if count != total:
        raise SystemExit(f"Count mismatch: {count} != {total}")

    reader_client = None
    writer_client = None
    backup = source.with_name(source.name + ".broken")
    if backup.exists():
        shutil.rmtree(backup)
    try:
        source.rename(backup)
        staging.rename(source)
    except OSError as exc:
        # A locked file (another process still holds Chroma) must never be
        # worked around by moving the new collection inside the old one.
        if source.exists() and (source / staging.name).exists():
            shutil.rmtree(source / staging.name, ignore_errors=True)
        if not source.exists() and backup.exists():
            backup.rename(source)
        raise SystemExit(
            f"Could not swap the repaired collection ({exc}); stop every process "
            f"using {source} and rerun. The rebuilt copy is kept at {staging.name}."
        ) from exc
    print(f"OK: repaired index in place; previous copy kept at {backup.name}")
    return count


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=CHROMA_DIR)
    parser.add_argument("--chunks", type=Path, default=PROCESSED_DIR / "chunks.jsonl")
    parser.add_argument("--collection", default=COLLECTION_NAME)
    args = parser.parse_args()
    repair(args.source, args.chunks, args.collection)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
