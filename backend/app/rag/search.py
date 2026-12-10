"""Public similarity-search API used by the chatbot backend."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from app.rag.config import CHROMA_DIR, COLLECTION_NAME, TOP_K
from app.rag.vectorstore import collection_count, encode_query, get_chroma_collection


def _build_where(
    *,
    language: str | None,
    doctype: str | None,
    topic: str | None,
    where: dict[str, Any] | None,
) -> dict[str, Any] | None:
    conditions: list[dict[str, Any]] = []
    if language:
        conditions.append({"language": language})
    if doctype:
        conditions.append({"doctype": doctype})
    if topic:
        conditions.append({"topic": topic})
    if where:
        if "$and" in where or "$or" in where:
            conditions.append(where)
        elif len(where) == 1 and next(iter(where)).startswith("$"):
            conditions.append(where)
        else:
            conditions.extend({key: value} for key, value in where.items())
    if not conditions:
        return None
    if len(conditions) == 1:
        return conditions[0]
    return {"$and": conditions}


def search(
    query: str,
    k: int = TOP_K,
    *,
    language: str | None = None,
    doctype: str | None = None,
    topic: str | None = None,
    where: dict[str, Any] | None = None,
    persist_directory: Path = CHROMA_DIR,
    collection_name: str = COLLECTION_NAME,
) -> list[dict]:
    """Return the k most relevant chunks with score, citation and metadata."""
    text = (query or "").strip()
    if len(text) < 2 or k <= 0:
        return []
    available = collection_count(
        persist_directory=persist_directory,
        collection_name=collection_name,
    )
    if available == 0:
        return []
    collection = get_chroma_collection(
        persist_directory=persist_directory,
        collection_name=collection_name,
    )
    where_filter = _build_where(
        language=language,
        doctype=doctype,
        topic=topic,
        where=where,
    )
    kwargs: dict[str, Any] = {
        "query_embeddings": [encode_query(text)],
        "n_results": min(k, available),
        "include": ["documents", "metadatas", "distances"],
    }
    if where_filter:
        kwargs["where"] = where_filter
    response = collection.query(**kwargs)
    ids = (response.get("ids") or [[]])[0]
    documents = (response.get("documents") or [[]])[0]
    metadatas = (response.get("metadatas") or [[]])[0]
    distances = (response.get("distances") or [[]])[0]

    results: list[dict] = []
    for rank, (chunk_id, document, metadata, distance) in enumerate(
        zip(ids, documents, metadatas, distances, strict=False),
        start=1,
    ):
        meta = dict(metadata or {})
        score = round(1.0 - float(distance), 4)
        title = meta.get("title") or meta.get("source_file") or chunk_id
        page_start = meta.get("page_start", "?")
        page_end = meta.get("page_end", page_start)
        language_value = meta.get("language", "?")
        results.append(
            {
                "rank": rank,
                "score": score,
                "text": document or "",
                "citation": f"{title} ({language_value}), tr. {page_start}-{page_end}",
                "metadata": meta,
            }
        )
    return results
