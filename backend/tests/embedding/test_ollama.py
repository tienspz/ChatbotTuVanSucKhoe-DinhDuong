import json

import httpx
import pytest

from app.core.config import Settings
from app.services.embedding.errors import (
    EmbeddingModelNotAvailableError,
    EmbeddingProviderError,
    EmptyEmbeddingInputError,
    InvalidEmbeddingResponseError,
)
from app.services.embedding.ollama import OllamaEmbeddingService


def _service(
    handler: httpx.MockTransport,
    *,
    batch_size: int = 8,
) -> OllamaEmbeddingService:
    return OllamaEmbeddingService(
        base_url="http://ollama.test:11434",
        model="qwen3-embedding:0.6b",
        timeout_seconds=5,
        batch_size=batch_size,
        client=httpx.Client(transport=handler),
    )


def test_empty_embedding_input_is_rejected() -> None:
    service = _service(httpx.MockTransport(lambda request: httpx.Response(200)))

    with pytest.raises(EmptyEmbeddingInputError):
        service.embed_documents([])
    with pytest.raises(EmptyEmbeddingInputError):
        service.embed_query("   ")


def test_normal_text_is_embedded_in_configured_batches() -> None:
    batch_sizes: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        batch_sizes.append(len(payload["input"]))
        return httpx.Response(
            200,
            json={"embeddings": [[float(len(text)), 1.0] for text in payload["input"]]},
        )

    service = _service(httpx.MockTransport(handler), batch_size=2)

    embeddings = service.embed_documents(["one", "two", "three"])

    assert embeddings == [[3.0, 1.0], [3.0, 1.0], [5.0, 1.0]]
    assert batch_sizes == [2, 1]


def test_vietnamese_text_is_sent_without_modification() -> None:
    captured_text: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        captured_text.extend(payload["input"])
        return httpx.Response(200, json={"embeddings": [[0.1, 0.2]]})

    service = _service(httpx.MockTransport(handler))

    service.embed_query("Chế độ ăn cân bằng là gì?")

    assert captured_text == ["Chế độ ăn cân bằng là gì?"]


def test_provider_failure_has_clear_error() -> None:
    service = _service(
        httpx.MockTransport(lambda request: httpx.Response(503, text="unavailable"))
    )

    with pytest.raises(EmbeddingProviderError, match="qwen3-embedding:0.6b"):
        service.embed_query("Dinh dưỡng cân bằng")


@pytest.mark.parametrize(
    "response",
    [
        {"embeddings": []},
        {"embeddings": [[0.1], [0.2]]},
        {"embeddings": [[0.1, 0.2], [0.3]]},
        {"invalid": "response"},
    ],
)
def test_invalid_provider_response_is_rejected(response: dict) -> None:
    service = _service(
        httpx.MockTransport(lambda request: httpx.Response(200, json=response))
    )

    with pytest.raises(InvalidEmbeddingResponseError):
        service.embed_query("Dinh dưỡng cân bằng")


def test_service_uses_centralized_configuration() -> None:
    settings = Settings(
        ollama_base_url="http://configured-ollama:11434",
        embedding_model="configured-model",
        embedding_batch_size=3,
        _env_file=None,
    )
    requested_urls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requested_urls.append(str(request.url))
        return httpx.Response(200, json={"embeddings": [[0.1, 0.2]]})

    service = OllamaEmbeddingService.from_settings(
        settings,
        client=httpx.Client(transport=httpx.MockTransport(handler)),
    )

    service.embed_query("test")

    assert service.model_name == "configured-model"
    assert requested_urls == ["http://configured-ollama:11434/api/embed"]


def test_missing_local_model_reports_pull_command() -> None:
    service = _service(
        httpx.MockTransport(
            lambda request: httpx.Response(
                200,
                json={"models": [{"name": "another-model:latest"}]},
            )
        )
    )

    with pytest.raises(
        EmbeddingModelNotAvailableError,
        match=r"ollama pull qwen3-embedding:0\.6b",
    ):
        service.validate_local_model()
