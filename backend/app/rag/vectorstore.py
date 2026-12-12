"""Local multilingual embeddings + ChromaDB persistence for the new corpus."""

from __future__ import annotations

import logging
import os
import sqlite3
from collections.abc import Iterable, Sequence
from functools import lru_cache
from pathlib import Path
from threading import Lock
from typing import Any

import chromadb
import numpy as np
import torch
from chromadb.config import Settings as ChromaSettings
from chromadb.errors import ChromaError, NotFoundError

from app.rag.runtime_lock import RAG_NATIVE_LOCK
from app.rag.config import (
    CHROMA_DIR,
    COLLECTION_NAME,
    EMBED_BATCH_SIZE,
    EMBED_MODEL,
    FALLBACK_EMBED_MODEL,
    LOCAL_EMBED_DIR,
    LOG_DIR,
    UPSERT_BATCH_SIZE,
)
from app.rag.pdf_extract import ExtractedPdf

logger = logging.getLogger(__name__)

_METADATA_KEY = "embedding_model"
_COLLECTIONS: dict[tuple[str, str], Any] = {}
_COLLECTION_LOCK = Lock()
_MODEL = None
_MODEL_NAME: str | None = None
_MODEL_LOCK = Lock()


class ChromaCatalogError(RuntimeError):
    """Raised when indexed PDF metadata cannot be read from ChromaDB."""


def _log_decision(message: str) -> None:
    try:
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        with (LOG_DIR / "decisions_rag.txt").open("a", encoding="utf-8") as handle:
            handle.write(message.rstrip() + "\n")
    except OSError:
        logger.warning("Could not append to decisions_rag.txt")


def is_e5(model_name: str) -> bool:
    return "e5" in model_name.casefold()


def _local_source(candidate: str) -> str | None:
    """Return the offline copy of the primary model when it is complete."""
    if candidate != EMBED_MODEL:
        return None
    ready = LOCAL_EMBED_DIR / "_READY"
    weights = LOCAL_EMBED_DIR / "model.safetensors"
    config = LOCAL_EMBED_DIR / "config.json"
    if (
        ready.is_file()
        and config.is_file()
        and weights.is_file()
        and weights.stat().st_size > 1_000_000
    ):
        return str(LOCAL_EMBED_DIR)
    return None


@lru_cache(maxsize=1)
def get_embedding_model() -> tuple[Any, str]:
    """Load the primary model, fall back once, and cache it for the process."""
    with _MODEL_LOCK:
        return _load_embedding_model()


def _load_embedding_model() -> tuple[Any, str]:
    global _MODEL, _MODEL_NAME
    if _MODEL is not None and _MODEL_NAME is not None:
        return _MODEL, _MODEL_NAME
    from sentence_transformers import SentenceTransformer

    torch.set_num_threads(min(8, os.cpu_count() or 1))
    for candidate in (EMBED_MODEL, FALLBACK_EMBED_MODEL):
        try:
            local = _local_source(candidate)
            source = local or candidate
            logger.info("Loading embedding model %s (source=%s)", candidate, source)
            model = SentenceTransformer(source, device="cpu")
            _MODEL = model
            _MODEL_NAME = candidate
            _log_decision(
                f"[Phase 5] Embedding model loaded: {candidate}"
                + (f" (offline copy {LOCAL_EMBED_DIR})" if local else "")
                + (" (fallback)" if candidate != EMBED_MODEL else "")
            )
            return model, candidate
        except Exception as exc:
            logger.warning("Could not load %s: %s", candidate, type(exc).__name__)
            _log_decision(
                f"[Phase 5] Could not load {candidate}: {type(exc).__name__}: {exc}"
            )
    raise RuntimeError(
        f"Could not load any embedding model ({EMBED_MODEL}, {FALLBACK_EMBED_MODEL})"
    )


def encode_passages(texts: Sequence[str]) -> list[list[float]]:
    with RAG_NATIVE_LOCK:
        model, name = get_embedding_model()
        prefix = "passage: " if is_e5(name) else ""
        inputs = [prefix + text for text in texts]
        with torch.no_grad():
            vectors = model.encode(
                inputs,
                batch_size=EMBED_BATCH_SIZE,
                normalize_embeddings=True,
                convert_to_numpy=True,
                show_progress_bar=False,
            )
    return np.asarray(vectors, dtype=np.float32).tolist()


def encode_query(text: str) -> list[float]:
    with RAG_NATIVE_LOCK:
        model, name = get_embedding_model()
        prefix = "query: " if is_e5(name) else ""
        with torch.no_grad():
            vector = model.encode(
                [prefix + text],
                batch_size=1,
                normalize_embeddings=True,
                convert_to_numpy=True,
                show_progress_bar=False,
            )
    return np.asarray(vector, dtype=np.float32)[0].tolist()


def get_chroma_collection(
    *,
    persist_directory: Path = CHROMA_DIR,
    collection_name: str = COLLECTION_NAME,
):
    """Open/create the cosine collection and refuse mixed embedding spaces."""
    key = (str(persist_directory.resolve()), collection_name)
    with RAG_NATIVE_LOCK, _COLLECTION_LOCK:
        if key in _COLLECTIONS:
            return _COLLECTIONS[key]
        _, model_name = get_embedding_model()
        client = chromadb.PersistentClient(
            path=key[0],
            settings=ChromaSettings(anonymized_telemetry=False),
        )
        try:
            collection = client.get_collection(
                collection_name, embedding_function=None
            )
            stored = (collection.metadata or {}).get(_METADATA_KEY)
            if stored and stored != model_name:
                raise RuntimeError(
                    "Embedding model mismatch: collection "
                    f"{collection_name!r} uses {stored!r}, current model is "
                    f"{model_name!r}. Refusing to mix vector spaces; rebuild "
                    "the collection."
                )
            if not stored:
                collection.modify(metadata={_METADATA_KEY: model_name})
        except NotFoundError:
            collection = client.create_collection(
                name=collection_name,
                configuration={"hnsw": {"space": "cosine"}},
                embedding_function=None,
                metadata={_METADATA_KEY: model_name},
            )
        _COLLECTIONS[key] = collection
        return collection


def collection_count(
    *,
    persist_directory: Path = CHROMA_DIR,
    collection_name: str = COLLECTION_NAME,
) -> int:
    with RAG_NATIVE_LOCK:
        return int(
            get_chroma_collection(
                persist_directory=persist_directory,
                collection_name=collection_name,
            ).count()
        )


def collection_model() -> str | None:
    metadata = get_chroma_collection().metadata or {}
    value = metadata.get(_METADATA_KEY)
    return str(value) if value is not None else None


def list_indexed_pdf_documents() -> tuple[dict[str, Any], ...]:
    try:
        client = chromadb.PersistentClient(
            path=str(CHROMA_DIR.resolve()),
            settings=ChromaSettings(anonymized_telemetry=False),
        )
        collection = client.get_collection(
            COLLECTION_NAME, embedding_function=None
        )
        indexed = collection.get(include=["metadatas"])
    except NotFoundError:
        return ()
    except (OSError, sqlite3.Error, ChromaError, RuntimeError) as exc:
        raise ChromaCatalogError(
            "Could not read indexed PDF metadata from ChromaDB."
        ) from exc

    documents: dict[str, dict[str, Any]] = {}
    for metadata in indexed.get("metadatas") or ():
        if not metadata:
            continue
        document_id = metadata.get("doc_id")
        title = metadata.get("title") or metadata.get("source_file")
        relative_path = str(metadata.get("rel_path") or "").replace("\\", "/")
        if (
            not isinstance(document_id, str)
            or not document_id.strip()
            or not isinstance(title, str)
            or not title.strip()
            or not relative_path.casefold().endswith(".pdf")
        ):
            continue

        try:
            page_count = max(
                0,
                int(metadata.get("page_end") or metadata.get("page_start") or 0),
            )
        except (TypeError, ValueError):
            page_count = 0

        document = documents.setdefault(
            document_id,
            {
                "document_id": document_id,
                "title": title.strip(),
                "topic": metadata.get("topic") or None,
                "language": metadata.get("language") or None,
                "page_count": 0,
            },
        )
        document["page_count"] = max(document["page_count"], page_count)

    ordered = sorted(
        documents.values(),
        key=lambda item: (
            str(item["topic"] or "").casefold(),
            str(item["title"]).casefold(),
        ),
    )
    return tuple(ordered)


def _delete_document(collection, doc_id: str) -> None:
    collection.delete(where={"doc_id": doc_id})


def replace_document_chunks(
    doc_id: str,
    chunks: Sequence[dict[str, Any]],
    embeddings: Sequence[Sequence[float]],
) -> int:
    if len(chunks) != len(embeddings):
        raise ValueError("chunk and embedding counts differ")
    collection = get_chroma_collection()
    existing = collection.get(where={"doc_id": doc_id}, include=[])
    existing_ids = set(existing.get("ids") or [])
    new_ids = [str(chunk["chunk_id"]) for chunk in chunks]
    for start in range(0, len(chunks), UPSERT_BATCH_SIZE):
        batch = chunks[start : start + UPSERT_BATCH_SIZE]
        batch_embeddings = embeddings[start : start + UPSERT_BATCH_SIZE]
        collection.upsert(
            ids=[str(chunk["chunk_id"]) for chunk in batch],
            embeddings=[list(vector) for vector in batch_embeddings],
            documents=[str(chunk["text"]) for chunk in batch],
            metadatas=[_chroma_metadata(chunk) for chunk in batch],
        )
    stale = sorted(existing_ids - set(new_ids))
    if stale:
        collection.delete(ids=stale)
    return len(chunks)


def _chroma_metadata(chunk: dict[str, Any]) -> dict[str, str | int | float | bool]:
    metadata: dict[str, str | int | float | bool] = {}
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


def index_documents(
    documents: Iterable[tuple[ExtractedPdf, Sequence[dict[str, Any]]]],
    *,
    valid_doc_ids: set[str] | None = None,
) -> int:
    """Embed and upsert every document, replacing any previous chunks."""
    total = 0
    for doc, chunks in documents:
        texts = [str(chunk["text"]) for chunk in chunks]
        embeddings = encode_passages(texts)
        count = replace_document_chunks(doc.doc_id, chunks, embeddings)
        total += count
        print(f"  indexed {doc.rel_path}: {count} chunks", flush=True)
    if valid_doc_ids is not None:
        collection = get_chroma_collection()
        payload = collection.get(include=["metadatas"])
        stale_ids = [
            chunk_id
            for chunk_id, metadata in zip(
                payload.get("ids") or [],
                payload.get("metadatas") or [],
                strict=False,
            )
            if str((metadata or {}).get("doc_id", "")) not in valid_doc_ids
        ]
        if stale_ids:
            collection.delete(ids=stale_ids)
            print(f"  pruned {len(stale_ids)} stale chunks", flush=True)
    return total
