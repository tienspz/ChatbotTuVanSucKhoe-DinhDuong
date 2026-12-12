# Instructions for coding agents

- Read `README.md`, `.agents/skills/`, `docs/AUDIT.md`, `docs/SPEC.md`, and
  `docs/TASKS.md` (cùng `planRoute.md`) before changing PDF extraction,
  embeddings, ChromaDB, request routing, or agent workflow.
- The active PDF pipeline is `backend/app/rag/`. Do not mistake the legacy
  modules under `backend/app/services/pdf_rag/`, `backend/app/services/embedding/`,
  `backend/app/services/vector_store/chroma_store.py`, or
  `backend/app/services/retrieval/service.py` for the active RAG implementation.
- Preserve the existing `data/` PDFs. Treat them as source evidence and do not
  rewrite, move, or delete them during ingestion or indexing.
- The active persistent collection is
  `artifacts/vector_store/chroma_db/health_nutrition_kb`, using the E5
  embedding space (`intfloat/multilingual-e5-base`). Never add vectors produced
  by a different embedding model to this collection.
- Follow the existing safety and citation behavior. Do not add a path from
  unsupported or unsafe questions directly to answer generation.
- Do not assume the ChromaDB snapshot is current after editing PDFs or index
  code. Verify it by running the ingestion/indexing and retrieval checks.
- Never copy private `.env` files, API keys, or local model caches into a
  delivery.
- Handoff scope to **Week 14**: implement `TASK-001` through `TASK-017` in
  `docs/TASKS.md` (`TASK-018` belongs to Week 15).
