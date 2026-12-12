"""Rebuild ``health_nutrition_kb`` from an existing ``chunks.jsonl`` snapshot.

PDF extraction is not repeated: ``artifacts/vector_store/processed/chunks.jsonl``
is the source of truth. Embedding runs in parallel worker processes and writes
float32 shards, then one process inserts them into a brand-new Chroma directory
that is swapped in only after the vector count matches. An interrupted run can
therefore never corrupt the live collection.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT / "backend"))

from app.rag.config import CHROMA_DIR, COLLECTION_NAME, EMBED_MODEL, PROCESSED_DIR

UPSERT_BATCH = 512
_MODEL = None


def _load_chunks(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        if line.strip():
            rows.append(json.loads(line))
    return rows


def _metadata(chunk: dict[str, Any]) -> dict[str, Any]:
    metadata: dict[str, Any] = {}
    for key, value in chunk.items():
        if key == "text":
            continue
        if isinstance(value, (str, int, float, bool)):
            metadata[key] = value
        elif value is None:
            metadata[key] = ""
        else:
            metadata[key] = str(value)
    return metadata


def _init_worker(threads: int) -> None:
    global _MODEL
    import torch

    torch.set_num_threads(threads)
    from app.rag.vectorstore import get_embedding_model

    _MODEL = get_embedding_model()


def _embed_shard(args: tuple[list[str], str, int]) -> str:
    global _MODEL
    texts, out_path, batch_size = args
    import numpy as np

    model, name = _MODEL if isinstance(_MODEL, tuple) else (None, "")
    prefix = "passage: " if "e5" in str(name).lower() else ""
    vectors = model.encode(
        [prefix + text for text in texts],
        batch_size=batch_size,
        normalize_embeddings=True,
        convert_to_numpy=True,
        show_progress_bar=False,
    )
    np.save(out_path, np.asarray(vectors, dtype=np.float32))
    return out_path


def _shards(items: list[Any], shard_size: int) -> list[list[Any]]:
    return [items[index : index + shard_size] for index in range(0, len(items), shard_size)]


def rebuild(
    chunks_path: Path,
    target: Path,
    *,
    limit: int | None = None,
    workers: int = 6,
    threads: int = 2,
    batch_size: int = 32,
) -> int:
    import numpy as np

    chunks = _load_chunks(chunks_path)
    if limit is not None:
        chunks = chunks[:limit]
    if not chunks:
        raise SystemExit(f"No chunks found in {chunks_path}")

    staging = target.with_name(target.name + ".building")
    if staging.exists():
        shutil.rmtree(staging)
    staging.mkdir(parents=True)
    shard_dir = staging / "_shards"
    shard_dir.mkdir()

    groups = _shards([str(chunk["text"]) for chunk in chunks], len(chunks) // (workers * 4) + 1)
    jobs = [
        (texts, str(shard_dir / f"shard-{index:04d}.npy"), batch_size)
        for index, texts in enumerate(groups)
    ]
    started = time.perf_counter()
    with ProcessPoolExecutor(
        max_workers=workers,
        initializer=_init_worker,
        initargs=(threads,),
    ) as pool:
        for done, _ in enumerate(pool.map(_embed_shard, jobs), start=1):
            if done % 5 == 0 or done == len(jobs):
                elapsed = time.perf_counter() - started
                print(
                    f"  embedded {min(done * len(groups[0]), len(chunks))}/{len(chunks)} "
                    f"chunks in {elapsed:.0f}s",
                    flush=True,
                )

    import chromadb
    from chromadb.config import Settings as ChromaSettings

    client = chromadb.PersistentClient(
        path=str(staging), settings=ChromaSettings(anonymized_telemetry=False)
    )
    collection = client.create_collection(
        name=COLLECTION_NAME,
        configuration={"hnsw": {"space": "cosine"}},
        embedding_function=None,
        metadata={"embedding_model": EMBED_MODEL},
    )

    offset = 0
    for shard_path in sorted(shard_dir.glob("shard-*.npy")):
        vectors = np.load(shard_path)
        for start in range(0, len(vectors), UPSERT_BATCH):
            batch_vectors = vectors[start : start + UPSERT_BATCH]
            batch = chunks[offset : offset + len(batch_vectors)]
            if not len(batch_vectors) or not batch:
                continue
            collection.add(
                ids=[str(chunk["chunk_id"]) for chunk in batch],
                documents=[str(chunk["text"]) for chunk in batch],
                metadatas=[_metadata(chunk) for chunk in batch],
                embeddings=batch_vectors.tolist(),
            )
            offset += len(batch_vectors)
        print(f"  inserted {offset}/{len(chunks)}", flush=True)

    count = collection.count()
    client = None
    if count != len(chunks):
        raise SystemExit(f"Count mismatch: {count} != {len(chunks)}")
    shutil.rmtree(shard_dir, ignore_errors=True)
    if target.exists():
        shutil.rmtree(target)
    try:
        staging.rename(target)
    except OSError:
        shutil.move(str(staging), str(target))
    print(f"OK: {count} vectors in {target}")
    return count


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chunks", type=Path, default=PROCESSED_DIR / "chunks.jsonl")
    parser.add_argument("--target", type=Path, default=CHROMA_DIR)
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 4) // 3))
    parser.add_argument("--threads", type=int, default=2)
    parser.add_argument("--batch-size", type=int, default=32)
    args = parser.parse_args()
    rebuild(
        args.chunks,
        args.target,
        limit=args.limit,
        workers=args.workers,
        threads=args.threads,
        batch_size=args.batch_size,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
