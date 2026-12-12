"""Configuration for the PDF -> chunk -> ChromaDB knowledge pipeline.

Everything here is intentionally independent from the legacy backend Chroma
configuration.  The old stores were moved to ``_kb_workspace/old_removed`` and
must not be reused.
"""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import dotenv_values

# backend/app/rag/config.py -> ROOT
ROOT = Path(__file__).resolve().parents[3]

# The project .env supplies defaults for the retrieval flags below without
# mutating os.environ (tests must not inherit production credentials). A
# variable already exported in the real environment keeps precedence.
_ENV_FILE: dict[str, str] = (
    {key: value for key, value in dotenv_values(ROOT / ".env").items() if value is not None}
    if (ROOT / ".env").is_file()
    else {}
)


def _get(name: str, default: str) -> str:
    value = os.environ.get(name)
    if value is None:
        value = _ENV_FILE.get(name)
    return default if value is None else value

DATA_DIR = Path(_get("RAG_DATA_DIR", str(ROOT / "data")))
VECTOR_DIR = Path(
    _get("RAG_VECTOR_DIR", str(ROOT / "artifacts" / "vector_store"))
)
CHROMA_DIR = Path(_get("RAG_CHROMA_DIR", str(VECTOR_DIR / "chroma_db")))
PROCESSED_DIR = Path(_get("RAG_PROCESSED_DIR", str(VECTOR_DIR / "processed")))
LOG_DIR = ROOT / "_kb_workspace" / "logs"

COLLECTION_NAME = _get("RAG_COLLECTION_NAME", "health_nutrition_kb")

# E5 is the primary model; the fallback is only used if the download fails.
EMBED_MODEL = _get("RAG_EMBED_MODEL", "intfloat/multilingual-e5-base")
FALLBACK_EMBED_MODEL = _get(
    "RAG_FALLBACK_EMBED_MODEL",
    "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",
)
# Optional offline copy of the primary model (downloaded with curl).
LOCAL_EMBED_DIR = Path(
    _get(
        "RAG_LOCAL_EMBED_DIR",
        str(ROOT / "_kb_workspace" / "models" / "multilingual-e5-base"),
    )
)

CHUNK_SIZE = int(_get("RAG_CHUNK_SIZE", "1000"))
CHUNK_OVERLAP = int(_get("RAG_CHUNK_OVERLAP", "150"))
MIN_CHUNK = int(_get("RAG_MIN_CHUNK", "120"))

EMBED_BATCH_SIZE = int(_get("RAG_EMBED_BATCH_SIZE", "32"))
UPSERT_BATCH_SIZE = int(_get("RAG_UPSERT_BATCH_SIZE", "64"))
TOP_K = int(_get("RAG_TOP_K", "5"))

# Hybrid retrieval (dense E5 + BM25 + Reciprocal Rank Fusion).
HYBRID_ENABLED = _get("RAG_HYBRID_ENABLED", "true").strip().lower() in {
    "1",
    "true",
    "yes",
    "on",
}
HYBRID_CANDIDATES = int(_get("RAG_HYBRID_CANDIDATES", "25"))
RRF_K = int(_get("RAG_RRF_K", "60"))
QUERY_TRANSLATION_ENABLED = _get(
    "RAG_QUERY_TRANSLATION_ENABLED", "true"
).strip().lower() in {"1", "true", "yes", "on"}
# Domain phrase expansion adds deterministic English concept branches (e.g.
# "muối" -> the exact WHO recommendation wording) without an LLM.
QUERY_EXPANSION_ENABLED = _get(
    "RAG_QUERY_EXPANSION_ENABLED", "true"
).strip().lower() in {"1", "true", "yes", "on"}
QUERY_EXPANSION_WEIGHT = float(_get("RAG_QUERY_EXPANSION_WEIGHT", "0.6"))
# Exact canonical phrases return the whole source page as context (small-to-big)
# so the recommendation bullets are not split away from the matched sentence.
EXACT_PAGE_CONTEXT_CHARS = int(_get("RAG_EXACT_PAGE_CHARS", "6000"))

# Multilingual reranker (cross-encoder) and the calibrated abstention score.
RERANK_ENABLED = _get("RAG_ENABLE_RERANKER", "true").strip().lower() in {
    "1",
    "true",
    "yes",
    "on",
}
RERANKER_MODEL = _get(
    "RAG_RERANKER_MODEL", "cross-encoder/mmarco-mMiniLMv2-L12-H384-v1"
)
RERANKER_TOP_N = int(_get("RAG_RERANKER_TOP_N", "24"))


def _optional_float(name: str) -> float | None:
    raw = _get(name, "").strip()
    if not raw:
        return None
    try:
        return float(raw)
    except ValueError:
        return None


# ``None`` disables the gate; any value (including a negative logit) enables it.
RERANKER_SCORE_THRESHOLD: float | None = _optional_float("RERANKER_SCORE_THRESHOLD")

CHUNKS_PATH = PROCESSED_DIR / "chunks.jsonl"
DOCUMENTS_PATH = PROCESSED_DIR / "documents.jsonl"
EXTRACT_REPORT_PATH = PROCESSED_DIR / "extract_report.csv"

DOC_ID_LENGTH = 16


def ensure_directories() -> None:
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    CHROMA_DIR.mkdir(parents=True, exist_ok=True)
    LOG_DIR.mkdir(parents=True, exist_ok=True)
