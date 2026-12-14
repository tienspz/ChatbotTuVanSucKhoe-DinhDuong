import httpx
import pytest

from app.core.config import Settings
from app.services.advisor.errors import AdvisorModelUnavailableError
from app.services.model_catalog import (
    clear_model_catalog_cache,
    list_chat_models,
    resolve_chat_model,
)


@pytest.fixture(autouse=True)
def _isolated_catalog_cache():
    """Each test patches a different Ollama tag response for the same base URL."""
    clear_model_catalog_cache()
    yield
    clear_model_catalog_cache()


def _ollama_response(models: list[dict[str, str]]) -> httpx.Response:
    return httpx.Response(
        200,
        json={"models": models},
        request=httpx.Request("GET", "http://ollama.test/api/tags"),
    )


def test_model_catalog_excludes_embedding_models_and_marks_missing_configured_model(
    monkeypatch,
):
    monkeypatch.setattr(
        "app.services.model_catalog.httpx.get",
        lambda *_args, **_kwargs: _ollama_response(
            [
                {"name": "qwen3-embedding:0.6b"},
                {"name": "llama3.2:3b"},
            ]
        ),
    )
    settings = Settings(
        _env_file=None,
        ollama_base_url="http://ollama.test",
        llm_model="qwen3:4b",
    )

    options = list_chat_models(settings)

    assert [option.id for option in options] == [
        "gemini:gemini-3.1-flash-lite",
        "ollama:llama3.2:3b",
    ]
    assert not options[0].available
    assert options[1].available


def test_unavailable_model_cannot_be_selected(monkeypatch):
    monkeypatch.setattr(
        "app.services.model_catalog.httpx.get",
        lambda *_args, **_kwargs: _ollama_response(
            [{"name": "qwen3-embedding:0.6b"}]
        ),
    )
    settings = Settings(_env_file=None, ollama_base_url="http://ollama.test")

    with pytest.raises(AdvisorModelUnavailableError, match="Chưa cài model"):
        resolve_chat_model(settings, "ollama:qwen3:4b-instruct")


def test_unknown_model_cannot_be_selected(monkeypatch):
    monkeypatch.setattr(
        "app.services.model_catalog.httpx.get",
        lambda *_args, **_kwargs: _ollama_response(
            [{"name": "llama3.2:3b"}]
        ),
    )

    with pytest.raises(AdvisorModelUnavailableError, match="không được hỗ trợ"):
        resolve_chat_model(Settings(_env_file=None), "ollama:custom-model")


def test_model_catalog_cache_avoids_repeated_discovery(monkeypatch) -> None:
    calls = {"count": 0}

    def fake_get(*_args, **_kwargs):
        calls["count"] += 1
        return _ollama_response([{"name": "llama3.2:3b"}])

    monkeypatch.setattr("app.services.model_catalog.httpx.get", fake_get)
    settings = Settings(
        _env_file=None,
        ollama_base_url="http://ollama-cache.test",
        model_catalog_cache_seconds=30,
    )

    first = list_chat_models(settings)
    second = list_chat_models(settings)

    assert calls["count"] == 1
    assert first == second


def test_model_catalog_cache_can_be_disabled(monkeypatch) -> None:
    calls = {"count": 0}

    def fake_get(*_args, **_kwargs):
        calls["count"] += 1
        return _ollama_response([{"name": "llama3.2:3b"}])

    monkeypatch.setattr("app.services.model_catalog.httpx.get", fake_get)
    settings = Settings(
        _env_file=None,
        ollama_base_url="http://ollama-nocache.test",
        model_catalog_cache_seconds=0,
    )

    list_chat_models(settings)
    list_chat_models(settings)

    assert calls["count"] == 2


def test_unsupported_qwen3_4b_is_hidden_and_instruct_variant_is_available(
    monkeypatch,
):
    monkeypatch.setattr(
        "app.services.model_catalog.httpx.get",
        lambda *_args, **_kwargs: _ollama_response(
            [
                {"name": "qwen3:4b"},
                {"name": "qwen3:4b-instruct"},
            ]
        ),
    )
    settings = Settings(_env_file=None, ollama_base_url="http://ollama.test")

    options = {option.id: option for option in list_chat_models(settings)}

    assert "ollama:qwen3:4b" not in options
    assert options["ollama:qwen3:4b-instruct"].available


def test_thinking_only_qwen3_4b_cannot_be_selected(monkeypatch):
    monkeypatch.setattr(
        "app.services.model_catalog.httpx.get",
        lambda *_args, **_kwargs: _ollama_response([{"name": "qwen3:4b"}]),
    )

    with pytest.raises(AdvisorModelUnavailableError, match="đã bị loại"):
        resolve_chat_model(
            Settings(_env_file=None, ollama_base_url="http://ollama.test"),
            "ollama:qwen3:4b",
        )


def test_gemini_selection_does_not_depend_on_ollama(monkeypatch):
    def ollama_must_not_be_called(*_args, **_kwargs):
        raise AssertionError("Gemini selection should not query Ollama")

    monkeypatch.setattr("app.services.model_catalog.httpx.get", ollama_must_not_be_called)
    settings = Settings(
        _env_file=None,
        gemini_api_key="test-key",
        gemini_model="gemini-3.1-flash-lite",
    )

    selected = resolve_chat_model(settings, "gemini:gemini-3.1-flash-lite")

    assert selected.provider == "gemini"
    assert selected.available


def test_configured_gemini_hydrogen_is_catalog_default_and_selectable(monkeypatch):
    monkeypatch.setattr(
        "app.services.model_catalog.httpx.get",
        lambda *_args, **_kwargs: _ollama_response([]),
    )
    settings = Settings(
        _env_file=None,
        llm_provider="gemini",
        gemini_api_key="test-key",
        gemini_model="gemini-4-hydrogen",
    )

    options = list_chat_models(settings)
    selected = resolve_chat_model(settings, "gemini:gemini-4-hydrogen")

    assert options[0].id == "gemini:gemini-4-hydrogen"
    assert options[0].name == "Gemini · gemini-4-hydrogen"
    assert options[0].available
    assert selected.name == "gemini-4-hydrogen"


def test_gemini_selection_requires_api_key():
    settings = Settings(_env_file=None, gemini_model="gemini-3.1-flash-lite")

    with pytest.raises(AdvisorModelUnavailableError, match="GEMINI_API_KEY"):
        resolve_chat_model(settings, "gemini:gemini-3.1-flash-lite")
