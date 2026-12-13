# Delivery package

This folder is a portable copy of the chatbot source, source PDFs, and the
prebuilt ChromaDB index. It deliberately excludes virtual environments,
`node_modules`, generated frontend builds, local credentials, and the E5 model
cache.

## Contents

- `backend/`, `frontend/`: application source and tests.
- `data/`: source PDFs, kept in their original language/topic folders.
- `artifacts/vector_store/chroma_db/`: persistent ChromaDB used by the active
  PDF RAG pipeline.
- `artifacts/ingestion_data/`: generated outputs from the separate web/source
  ingestion pipeline.
- `config/`: advice and safety policy.
- `scripts/`: maintenance, ingestion, evaluation, and verification utilities.
- `requirements.txt`, `frontend/package-lock.json`: dependency manifests.
- `.env.example`: configuration template; create a private `.env` locally.

## How PDF RAG works

1. `backend/app/rag/ingest.py` discovers PDFs under `data/`.
2. `backend/app/rag/pdf_extract.py` uses PyMuPDF (`pymupdf`) to extract text
   page by page and `pypdf` to read the PDF Info metadata fields.
3. `backend/app/rag/chunker.py` splits page text into chunks while retaining
   page and source metadata.
4. `backend/app/rag/vectorstore.py` uses Sentence Transformers with
   `intfloat/multilingual-e5-base` (CPU) to create normalized multilingual
   vectors. E5 passage inputs use the `passage: ` prefix and search inputs use
   `query: `.
5. ChromaDB persists vectors, chunk text, and metadata under
   `artifacts/vector_store/chroma_db/`, in collection
   `health_nutrition_kb`. The index is built from PDFs in `data/`; at runtime,
   the same E5 model must be available to embed each question before Chroma can
   search it.

The ChromaDB index is included so it does not need to be rebuilt for the
initial handoff. The E5 model itself is not included; Sentence Transformers
downloads it on first use unless the machine already has a local copy. The
rebuilt `health_nutrition_kb` collection was verified to contain 8,275 vectors
from the PDFs in `data/`, with metadata identifying
`intfloat/multilingual-e5-base`. The previous legacy collection is not carried
into this index.

## How a chat request is routed

`POST /api/chat` enters through `backend/app/api/`. The chat/advisor services
apply advice and health-safety checks before searching the indexed PDFs in
ChromaDB. Supported questions are answered only when retrieved PDF evidence is
sufficient; unsupported questions receive a safe fallback. The answer is
validated against the retrieved evidence and includes citations from the PDF
metadata. Clicking a Level 2 suggestion also constrains retrieval to that
suggestion's selected PDF.

## Saved conversations

The first successful `POST /api/chat` creates a local SQLite conversation and
returns `conversation_id`. Send that ID with later requests to continue the
same conversation; only the latest `CONVERSATION_HISTORY_LIMIT` messages are
provided as context. Short food follow-ups inherit the recent context only
when the latest user message names exactly one known food; ambiguous follow-ups
are not guessed. Clearly linked meal follow-ups (such as changing a food,
asking about accompaniments or portions, or activity after a meal) can retain
an explicit health condition from the user's uninterrupted question chain.
Personal diet follow-ups (such as a post-workout meal or a drink substitution)
also retain explicit preferences like eating vegetarian, avoiding cow's milk,
or reducing sugary drinks; unrelated questions do not inherit that context.
An unrelated topic breaks that chain, and prior assistant text is never used
as user-provided evidence. The normal safety policy, PDF retrieval, evidence
sufficiency, and citation validation still run for every turn.
Conversation messages and their chat log are saved in one transaction so a
failed save cannot leave a partial exchange that a retry could duplicate.

The backend also exposes `POST /api/conversations`, `GET /api/conversations`,
`GET /api/conversations/{conversation_id}`, `PATCH /api/conversations/{conversation_id}`
(rename) and `DELETE /api/conversations/{conversation_id}` (hard delete) so the
frontend can restore the active conversation after a page reload and manage it
from the history menu. Deleting removes the conversation and its messages from
SQLite; the action cannot be undone. `DELETE /api/conversations` clears all
saved conversations and chat logs while preserving the local document catalog.
Conversation data is local to the machine.
The React app stores only the active conversation ID in browser local storage;
starting **Chat mới** opens an empty conversation but leaves old conversations
available in SQLite. Use **Xóa toàn bộ lịch sử** in the history menu to remove
all saved conversations; the app asks for confirmation before deleting them.

## Run on a new Windows machine

Use Python 3.11+ and a Node.js version supported by Vite (20.19+ or 22.12+).
Install Ollama and its configured chat model for the default local answer
generation, or configure a Gemini API key in a private `.env`. Retrieval also
requires the E5 embedding model described above.

From this directory:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install torch==2.15.0+cpu --index-url https://download.pytorch.org/whl/cpu
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
if (!(Test-Path .env)) { Copy-Item .env.example .env }
Set-Location frontend
npm ci
if (!(Test-Path .env.local)) { Copy-Item .env.example .env.local }
npm run dev
```

Keep the current directory layout: the backend resolves `data/`, `config/`, and
the ChromaDB path relative to the package root. `npm run dev` starts the
frontend and backend. Install the CPU-only PyTorch wheel from its official
index before the rest of `requirements.txt`; the manifest pins this wheel, and
installing all requirements from PyPI alone cannot resolve it. The dev script
starts or connects to Ollama when `LLM_PROVIDER=ollama` (the default), and
skips Ollama when `LLM_PROVIDER=gemini`. The guarded `.env` copies preserve
existing local configuration; consult `.env.example` for provider settings.
Do not copy real API keys into the delivery package.
Query translation uses the independently pinned `QUERY_TRANSLATION_MODEL` and
a persistent SQLite cache under `_kb_workspace/cache/`. Set
`RAG_EVALUATION_MODE=true` only for evaluations that must mark translation
failures as unmeasured rather than falling back to untranslated retrieval.

The local conversation database path is resolved independently of the shell's
working directory. If `npm run dev` finds an older or unrelated backend on port
8000, it stops with an instruction to stop that backend before restarting; this
prevents the frontend from silently loading history from another SQLite file.

To rebuild the index from the PDFs, run this from the delivery root after
installing dependencies and making the E5 model available:

```powershell
Push-Location backend
& ..\.venv\Scripts\python.exe -m app.rag.ingest
Pop-Location
```

Re-indexing changes the delivered ChromaDB and derived files under
`artifacts/vector_store/`; keep a backup if the prebuilt index must be
preserved. The chatbot does not use a CSV or structured nutrition database.
Local application/chat history is intentionally not transferred.

## Agent entry point

Read `AGENTS.md` in this folder, then `.agents/skills/` and the planning/design
docs under `docs/` (`docs/AUDIT.md`, `docs/REQ.md`, `docs/SPEC.md`,
`docs/TASKS.md`) before changing the RAG, routing, or agent workflow code.
