"""Readiness checks only: no generation, embedding, indexing or model downloads."""

import importlib.util
import os
import sys
from pathlib import Path
from typing import Callable
from urllib.parse import urlsplit

import httpx
from dotenv import dotenv_values

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT / "backend"))

from app.core.config import Settings  # noqa: E402
from app.services.bmi.loader import load_bmi_classification_csv  # noqa: E402
from app.services.document.manifest import load_dataset_manifest  # noqa: E402
from app.services.nutrition.loader import load_food_composition_csv  # noqa: E402


def frontend_configuration(root: Path) -> dict[str, str | None]:
    """Vite development env precedence; return public fields only."""
    values: dict[str, str | None] = {}
    for name in (".env", ".env.local", ".env.development", ".env.development.local"):
        path = root / "frontend" / name
        if path.is_file():
            loaded = dotenv_values(path, interpolate=False)
            for field in ("VITE_API_BASE_URL", "VITE_CHAT_MAX_MESSAGE_LENGTH"):
                if field in loaded:
                    values[field] = loaded[field]
    for field in ("VITE_API_BASE_URL", "VITE_CHAT_MAX_MESSAGE_LENGTH"):
        if field in os.environ:
            values[field] = os.environ[field]
    return values


def inspect_chroma(settings: Settings, root: Path) -> int:
    """Do not use project's get-or-create factory during preflight."""
    directory = settings.chroma_persist_directory
    if not directory.is_absolute():
        directory = root / directory
    if not directory.is_dir() or not (directory / "chroma.sqlite3").is_file():
        raise ValueError("Existing Chroma storage required")
    import chromadb
    from chromadb.config import Settings as ChromaSettings
    client = chromadb.PersistentClient(path=str(directory), settings=ChromaSettings(anonymized_telemetry=False))
    collection = client.get_collection(settings.chroma_collection_name)
    count = collection.count()
    if count == 0:
        raise ValueError("Existing collection is empty")
    return count


def run_preflight(settings: Settings, *, root: Path = PROJECT_ROOT,
                  client: httpx.Client | None = None,
                  chroma_check: Callable[[Settings, Path], int] = inspect_chroma) -> list[dict[str, str]]:
    results: list[dict[str, str]] = []
    def record(status: str, name: str, text: str) -> None:
        results.append({"status": status, "check": name, "message": text})

    record("PASS" if sys.version_info >= (3, 11) else "FAIL", "python", "Python 3.11+ required.")
    dependencies = ("fastapi", "pydantic_settings", "httpx", "chromadb", "pypdf", "docx", "langchain_google_genai")
    record("PASS" if all(importlib.util.find_spec(name) for name in dependencies) else "FAIL",
           "dependencies", "Required backend packages importable; use the project virtual environment.")
    required = ("backend/app/main.py", "requirements.txt", "frontend/package.json",
                "frontend/.env.example", "eval/e2e_demo_questions.json")
    record("PASS" if all((root / path).is_file() for path in required) else "FAIL",
           "project_files", "Backend, frontend and Phase 7 dataset files present.")
    manifest_path = settings.dataset_manifest_path
    if not manifest_path.is_absolute():
        manifest_path = root / manifest_path
    try:
        manifest = load_dataset_manifest(manifest_path)
        record("PASS", "manifest", "Manifest references/checksums validated; raw documents present.")
        food = next(e for e in manifest.manifest.documents if e.document_type == "food_composition_table")
        foods = load_food_composition_csv(
            manifest.resolve_document_path(food), source_document_id=food.document_id
        )
        record("PASS", "nutrition_csv", f"Food composition schema validated ({len(foods)} records).")
        bmi = next(e for e in manifest.manifest.documents if e.document_type == "bmi_classification_table")
        ranges = load_bmi_classification_csv(
            manifest.resolve_document_path(bmi), source_document_id=bmi.document_id
        )
        record("PASS", "bmi_csv", f"BMI classification schema validated ({len(ranges)} ranges).")
        if food.provenance.provenance_type == "unverified":
            record("WARN", "food_provenance",
                   "Food composition source is unverified; retain visible warning.")
        if manifest.manifest.dataset_provenance.verification_status != "fully_verified":
            record("WARN", "corpus_verification", "Corpus is not fully independently verified; cross-check original documents.")
    except Exception:
        record("FAIL", "dataset", "Manifest/raw file/structured CSV unavailable or invalid; no raw exception displayed.")
    record("PASS", "provider", f"Configured provider: {settings.llm_provider}; no failover.")
    if settings.llm_provider == "gemini":
        present = bool(settings.gemini_api_key and settings.gemini_api_key.get_secret_value().strip())
        record("PASS" if present else "FAIL", "gemini_key", "Backend Gemini key presence checked; value never displayed.")
        record("PASS" if settings.gemini_model == "gemini-3.1-flash-lite" else "WARN", "gemini_model",
               "Phase 7 formal model must be gemini-3.1-flash-lite; access/quota not proven by preflight.")
    else:
        record("WARN", "formal_gemini_evaluation", "Local provider configured; not the formal Phase 7 Gemini run.")
    owned_client = client is None
    session = client or httpx.Client(timeout=5, trust_env=False)
    try:
        tags = session.get(f"{settings.ollama_base_url.rstrip('/')}/api/tags")
        tags.raise_for_status()
        installed = {item.get("name") for item in tags.json()["models"]} | {item.get("model") for item in tags.json()["models"]}
        record("PASS", "ollama", "Ollama reachable; tags queried without inference.")
        record("PASS" if settings.embedding_model in installed else "FAIL", "embedding_model", "Configured local embedding model installation checked.")
        record("PASS" if settings.embedding_model == "qwen3-embedding:0.6b" else "WARN", "embedding_baseline", "Phase 7 baseline expects qwen3-embedding:0.6b.")
        if settings.llm_provider == "ollama":
            record("PASS" if settings.llm_model in installed else "FAIL", "local_llm_model", "Configured local generation model installation checked.")
    except Exception:
        record("FAIL", "ollama", "Ollama/model inventory unavailable; no provider response displayed.")
    finally:
        if owned_client:
            session.close()
    try:
        count = chroma_check(settings, root)
        record("PASS", "chroma", f"Existing collection accessible: {count} records; no indexing/reset.")
    except Exception:
        record("FAIL", "chroma", "Existing Chroma directory/collection unavailable or empty; preflight does not create it.")
    record("PASS" if (root / "frontend/src/pages/ChatPage.jsx").is_file() else "FAIL",
           "frontend", "React chat page present.")
    try:
        env = frontend_configuration(root)
        origin = env.get("VITE_API_BASE_URL") or "http://127.0.0.1:8000"
        parsed = urlsplit(origin)
        if (parsed.scheme != "http" or parsed.hostname not in {"localhost", "127.0.0.1", "::1"}
                or parsed.username or parsed.password or parsed.path not in {"", "/"} or parsed.query or parsed.fragment):
            raise ValueError("Local frontend API origin required")
        if int(env.get("VITE_CHAT_MAX_MESSAGE_LENGTH") or "2000") != settings.chat_max_message_length:
            raise ValueError("Frontend/backend input limits differ")
        if not any(o in settings.cors_origins for o in ("http://127.0.0.1:5173", "http://localhost:5173")):
            raise ValueError("Local CORS origin unavailable")
        record("PASS", "frontend_env", "Local API URL/input limit/CORS checked; defaults apply if frontend env absent.")
    except Exception:
        record("FAIL", "frontend_env", "Frontend local URL/limit/CORS invalid; public env values not echoed.")
    return results


def main() -> int:
    try:
        results = run_preflight(Settings())
    except Exception:
        print("FAIL: Configuration/dependencies unavailable; use project .venv and check .env (values hidden).")
        return 1
    for result in results:
        print(f"{result['status']}: {result['check']} — {result['message']}")
    return int(any(result["status"] == "FAIL" for result in results))


if __name__ == "__main__":
    raise SystemExit(main())
