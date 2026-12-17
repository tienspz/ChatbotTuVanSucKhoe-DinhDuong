from functools import lru_cache
from pathlib import Path
from typing import Literal

from fastapi import Request
from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


_PROJECT_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    """Centralized application configuration loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
        hide_input_in_errors=True,
    )

    app_name: str = "VLU Health & Nutrition Advisory Chatbot"
    app_version: str = "0.1.0"
    app_env: Literal["development", "test", "production"] = "development"
    app_host: str = "127.0.0.1"
    app_port: int = Field(default=8000, ge=1, le=65535)
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    cors_origins: list[str] = Field(
        default_factory=lambda: [
            "http://127.0.0.1:5173",
            "http://localhost:5173",
        ]
    )

    ollama_base_url: str = "http://127.0.0.1:11434"
    llm_provider: Literal["ollama", "gemini"] = "ollama"
    llm_model: str = "qwen3:4b-instruct"
    query_translation_model: str = "qwen3:4b-instruct"
    query_translation_cache_path: Path = (
        _PROJECT_ROOT / "_kb_workspace" / "cache" / "query_translations.sqlite3"
    )
    rag_evaluation_mode: bool = False
    gemini_api_key: SecretStr | None = Field(default=None, repr=False, exclude=True)
    gemini_model: str = Field(default="gemini-3.1-flash-lite", min_length=1)
    gemini_timeout_seconds: int = Field(default=60, gt=0)
    gemini_max_retries: int = Field(default=2, ge=0, le=2)
    gemini_retry_base_seconds: float = Field(default=1.0, gt=0, le=10, allow_inf_nan=False)
    gemini_retry_max_delay_seconds: float = Field(default=10.0, gt=0, le=30, allow_inf_nan=False)
    # Gemini 4 reasoning tokens count against max_output_tokens. Keep extra
    # room so thinking cannot consume the final-answer budget.
    gemini_thinking_headroom_tokens: int = Field(default=2048, ge=0, le=8192)
    embedding_provider: Literal["ollama"] = "ollama"
    embedding_model: str = "qwen3-embedding:0.6b"

    vector_db: Literal["chroma"] = "chroma"
    chroma_persist_directory: Path = Path("artifacts/vector_store_legacy")
    chroma_collection_name: str = "vlu_health_nutrition"
    # New PDF RAG pipeline (docs/rag/PROMPT_RAG.md); deliberately separate from the
    # legacy Chroma fields above, whose store was moved to old_removed.
    rag_data_dir: Path = Path("data")
    rag_chroma_dir: Path = Path("artifacts/vector_store/chroma_db")
    rag_collection_name: str = "health_nutrition_kb"
    rag_embedding_model: str = "intfloat/multilingual-e5-base"
    rag_top_k: int = Field(default=5, gt=0)
    raw_documents_directory: Path = Path("artifacts/ingestion_data/raw/health-nutrition")
    processed_documents_directory: Path = Path("artifacts/ingestion_data/processed")
    evaluation_dataset_path: Path = Path("eval/retrieval_questions.json")

    chat_max_message_length: int = Field(default=2000, gt=0, le=10000)
    conversation_history_limit: int = Field(default=12, ge=2, le=40)
    application_database_path: Path = (
        _PROJECT_ROOT / "artifacts" / "app_data" / "chatbot.sqlite3"
    )
    # Kept for explicitly invoked legacy demo/evaluation tools; chat runtime is PDF-only.
    dataset_manifest_path: Path = Path(
        "artifacts/structured_data/manifests/health-nutrition-vn.json"
    )
    structured_database_path: Path = Path(
        "artifacts/structured_data/processed/structured/health_nutrition.sqlite3"
    )
    advice_policy_path: Path = Path("config/advice_policy.yaml")
    demo_questions_dir: Path = Path("demo/questions")

    chunk_size: int = Field(default=800, gt=0)
    chunk_overlap: int = Field(default=100, ge=0)
    retrieval_top_k: int = Field(default=5, gt=0)
    retrieval_score_threshold: float | None = Field(default=None, ge=0.0)
    max_context_tokens: int = Field(default=4000, gt=0)

    llm_temperature: float = Field(default=0.0, ge=0.0, le=2.0)
    llm_max_output_tokens: int = Field(default=768, gt=0)
    llm_request_timeout_seconds: int = Field(default=120, gt=0)
    embedding_batch_size: int = Field(default=8, gt=0)
    ollama_request_timeout_seconds: int = Field(default=120, gt=0)
    # Keep local Ollama models resident so the next question does not pay a
    # multi-second model load after the default 5-minute idle unload.
    ollama_keep_alive: str = Field(default="30m", min_length=1)
    # Explicit context window so Ollama never truncates the system prompt.
    ollama_num_ctx: int = Field(default=8192, ge=1024, le=131072)
    # Long-term memory tables are opt-in; conversation history stays per-turn.
    enable_long_term_memory: bool = False
    conversation_summary_keep_recent: int = Field(default=6, ge=0, le=40)
    # Load Chroma, embeddings and the generation model in the background at
    # startup so the first user question is served warm.
    warmup_on_startup: bool = True
    # Cache Ollama model discovery in `/api/models`; the catalog changes only
    # when a model is installed, so a short TTL avoids a round trip per load.
    model_catalog_cache_seconds: float = Field(
        default=30.0, ge=0.0, le=3600.0, allow_inf_nan=False
    )

    allowed_document_extensions: list[str] = Field(
        default_factory=lambda: [".pdf", ".docx", ".txt"]
    )
    max_document_size_mb: int = Field(default=25, gt=0)

    @field_validator("application_database_path", mode="before")
    @classmethod
    def resolve_application_database_path(cls, value: str | Path) -> Path:
        path = Path(value)
        if path == Path(":memory:"):
            return path
        if not path.is_absolute():
            path = _PROJECT_ROOT / path
        return path.resolve()

    @model_validator(mode="after")
    def validate_chunking_settings(self) -> "Settings":
        if self.chunk_overlap >= self.chunk_size:
            raise ValueError("chunk_overlap must be smaller than chunk_size")
        return self


@lru_cache
def load_settings() -> Settings:
    """Load and cache process-wide settings."""
    return Settings()


def get_settings(request: Request) -> Settings:
    """Resolve the settings instance attached to the current FastAPI app."""
    return request.app.state.settings
