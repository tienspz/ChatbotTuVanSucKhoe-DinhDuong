"""Configuration for the PDF -> chunk -> ChromaDB knowledge pipeline.

Everything here is intentionally independent from the legacy backend Chroma
configuration.  The old stores were moved to ``_kb_workspace/old_removed`` and
must not be reused.
"""

from __future__ import annotations

import os
from pathlib import Path

# backend/app/rag/config.py -> ROOT
ROOT = Path(__file__).resolve().parents[3]

DATA_DIR = Path(os.getenv("RAG_DATA_DIR", str(ROOT / "data")))
VECTOR_DIR = Path(
    os.getenv("RAG_VECTOR_DIR", str(ROOT / "artifacts" / "vector_store"))
)
CHROMA_DIR = Path(os.getenv("RAG_CHROMA_DIR", str(VECTOR_DIR / "chroma_db")))
PROCESSED_DIR = Path(os.getenv("RAG_PROCESSED_DIR", str(VECTOR_DIR / "processed")))
LOG_DIR = ROOT / "_kb_workspace" / "logs"

COLLECTION_NAME = os.getenv("RAG_COLLECTION_NAME", "health_nutrition_kb")

# E5 is the primary model; the fallback is only used if the download fails.
EMBED_MODEL = os.getenv("RAG_EMBED_MODEL", "intfloat/multilingual-e5-base")
FALLBACK_EMBED_MODEL = os.getenv(
    "RAG_FALLBACK_EMBED_MODEL",
    "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",
)
# Optional offline copy of the primary model (downloaded with curl).
LOCAL_EMBED_DIR = Path(
    os.getenv(
        "RAG_LOCAL_EMBED_DIR",
        str(ROOT / "_kb_workspace" / "models" / "multilingual-e5-base"),
    )
)

CHUNK_SIZE = int(os.getenv("RAG_CHUNK_SIZE", "1000"))
CHUNK_OVERLAP = int(os.getenv("RAG_CHUNK_OVERLAP", "150"))
MIN_CHUNK = int(os.getenv("RAG_MIN_CHUNK", "120"))

EMBED_BATCH_SIZE = int(os.getenv("RAG_EMBED_BATCH_SIZE", "32"))
UPSERT_BATCH_SIZE = int(os.getenv("RAG_UPSERT_BATCH_SIZE", "64"))
TOP_K = int(os.getenv("RAG_TOP_K", "5"))

CHUNKS_PATH = PROCESSED_DIR / "chunks.jsonl"
DOCUMENTS_PATH = PROCESSED_DIR / "documents.jsonl"
EXTRACT_REPORT_PATH = PROCESSED_DIR / "extract_report.csv"

DOC_ID_LENGTH = 16


def ensure_directories() -> None:
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    CHROMA_DIR.mkdir(parents=True, exist_ok=True)
    LOG_DIR.mkdir(parents=True, exist_ok=True)
