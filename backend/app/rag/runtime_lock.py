"""One process-wide lock around native RAG runtimes.

ChromaDB's native client and PyTorch both allocate large native buffers; calling
them concurrently from FastAPI's worker threads can crash the interpreter on
Windows. Retrieval, embedding and reranking therefore serialise on this lock.
"""

from __future__ import annotations

import threading

RAG_NATIVE_LOCK = threading.RLock()
