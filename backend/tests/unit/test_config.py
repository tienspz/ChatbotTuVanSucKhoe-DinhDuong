from pathlib import Path

import pytest
from pydantic import ValidationError

from app.core.config import Settings


def test_default_settings_match_mvp_scope() -> None:
    settings = Settings(_env_file=None)

    assert settings.app_name == "VLU Health & Nutrition Advisory Chatbot"
    assert settings.llm_provider == "ollama"
    assert settings.llm_model == "qwen3:4b-instruct"
    assert settings.llm_temperature == 0
    assert settings.llm_max_output_tokens == 768
    assert settings.gemini_thinking_headroom_tokens == 2048
    assert settings.embedding_provider == "ollama"
    assert settings.embedding_model == "qwen3-embedding:0.6b"
    assert settings.vector_db == "chroma"
    assert settings.chroma_collection_name == "vlu_health_nutrition"
    assert settings.raw_documents_directory == Path(
        "artifacts/ingestion_data/raw/health-nutrition"
    )
    assert settings.dataset_manifest_path == Path(
        "artifacts/structured_data/manifests/health-nutrition-vn.json"
    )
    assert settings.structured_database_path == Path(
        "artifacts/structured_data/processed/structured/health_nutrition.sqlite3"
    )
    assert settings.retrieval_score_threshold is None
    assert settings.evaluation_dataset_path == Path("eval/retrieval_questions.json")
    assert not hasattr(settings, "cohort_name")


def test_application_database_path_is_independent_of_working_directory(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    # tests/conftest.py redirects the default path during test runs; clear it
    # to exercise the production default resolution.
    monkeypatch.delenv("APPLICATION_DATABASE_PATH", raising=False)

    settings = Settings(_env_file=None)
    relative_override = Settings(
        _env_file=None,
        application_database_path=Path("custom") / "chat.sqlite3",
    )
    memory_database = Settings(
        _env_file=None,
        application_database_path=Path(":memory:"),
    )

    project_root = Path(__file__).resolve().parents[3]
    assert settings.application_database_path == (
        project_root / "artifacts" / "app_data" / "chatbot.sqlite3"
    )
    assert relative_override.application_database_path == (
        project_root / "custom" / "chat.sqlite3"
    )
    assert memory_database.application_database_path == Path(":memory:")


def test_chunk_overlap_must_be_smaller_than_chunk_size() -> None:
    with pytest.raises(ValidationError, match="chunk_overlap must be smaller"):
        Settings(chunk_size=100, chunk_overlap=100, _env_file=None)
