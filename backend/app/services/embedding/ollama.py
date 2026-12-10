# DEPRECATED (PROMPT_RAG): legacy Ollama embeddings for the removed Chroma
# store.  The active pipeline embeds locally with sentence-transformers E5.
import math
from collections.abc import Sequence

import httpx
from pydantic import BaseModel, ConfigDict, ValidationError

from app.core.config import Settings
from app.services.embedding.errors import (
    EmbeddingModelNotAvailableError,
    EmbeddingProviderError,
    EmptyEmbeddingInputError,
    InvalidEmbeddingResponseError,
)


class _OllamaEmbeddingResponse(BaseModel):
    model_config = ConfigDict(extra="ignore")

    embeddings: list[list[float]]


class _OllamaModel(BaseModel):
    model_config = ConfigDict(extra="ignore")

    name: str | None = None
    model: str | None = None


class _OllamaTagsResponse(BaseModel):
    model_config = ConfigDict(extra="ignore")

    models: list[_OllamaModel]


class OllamaEmbeddingService:
    """Synchronous local embeddings through Ollama's batch embed endpoint."""

    def __init__(
        self,
        *,
        base_url: str,
        model: str,
        timeout_seconds: float,
        batch_size: int,
        client: httpx.Client | None = None,
        keep_alive: str | None = None,
    ) -> None:
        if not base_url.strip():
            raise ValueError("Ollama base URL must not be blank")
        if not model.strip():
            raise ValueError("Embedding model must not be blank")
        if timeout_seconds <= 0:
            raise ValueError("Embedding timeout must be greater than zero")
        if batch_size <= 0:
            raise ValueError("Embedding batch size must be greater than zero")

        self._base_url = base_url.rstrip("/")
        self._model = model
        self._batch_size = batch_size
        self._client = client or httpx.Client(timeout=timeout_seconds)
        self._keep_alive = keep_alive

    @classmethod
    def from_settings(
        cls,
        settings: Settings,
        *,
        client: httpx.Client | None = None,
    ) -> "OllamaEmbeddingService":
        if settings.embedding_provider != "ollama":
            raise ValueError(
                f"Unsupported embedding provider: {settings.embedding_provider}"
            )
        return cls(
            base_url=settings.ollama_base_url,
            model=settings.embedding_model,
            timeout_seconds=settings.ollama_request_timeout_seconds,
            batch_size=settings.embedding_batch_size,
            client=client,
            keep_alive=settings.ollama_keep_alive,
        )

    @property
    def model_name(self) -> str:
        return self._model

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        validated_texts = self._validate_texts(texts)
        embeddings: list[list[float]] = []
        for start in range(0, len(validated_texts), self._batch_size):
            batch = validated_texts[start : start + self._batch_size]
            embeddings.extend(self._embed_batch(batch))
        self._validate_embedding_dimensions(embeddings)
        return embeddings

    def embed_query(self, text: str) -> list[float]:
        return self.embed_documents([text])[0]

    def validate_local_model(self) -> None:
        """Confirm Ollama is reachable and the configured model is installed."""
        try:
            response = self._client.get(f"{self._base_url}/api/tags")
            response.raise_for_status()
            parsed = _OllamaTagsResponse.model_validate(response.json())
        except (httpx.HTTPError, ValidationError, ValueError) as exc:
            raise EmbeddingProviderError(
                f"Ollama is unavailable at {self._base_url}: {exc}"
            ) from exc

        installed_models = {
            value
            for item in parsed.models
            for value in (item.name, item.model)
            if value is not None
        }
        if self._model not in installed_models:
            raise EmbeddingModelNotAvailableError(
                f"Ollama model '{self._model}' is not installed. "
                f"Run: ollama pull {self._model}"
            )

    def _embed_batch(self, texts: list[str]) -> list[list[float]]:
        payload: dict[str, object] = {"model": self._model, "input": texts}
        if self._keep_alive:
            payload["keep_alive"] = self._keep_alive
        try:
            response = self._client.post(
                f"{self._base_url}/api/embed",
                json=payload,
            )
            response.raise_for_status()
            parsed = _OllamaEmbeddingResponse.model_validate(response.json())
        except httpx.HTTPError as exc:
            raise EmbeddingProviderError(
                f"Ollama embedding request failed for model '{self._model}': {exc}"
            ) from exc
        except (ValidationError, ValueError) as exc:
            raise InvalidEmbeddingResponseError(
                f"Ollama returned an invalid embedding response: {exc}"
            ) from exc

        if len(parsed.embeddings) != len(texts):
            raise InvalidEmbeddingResponseError(
                "Ollama returned a different number of embeddings than inputs"
            )
        self._validate_embedding_dimensions(parsed.embeddings)
        return parsed.embeddings

    @staticmethod
    def _validate_texts(texts: Sequence[str]) -> list[str]:
        if not texts:
            raise EmptyEmbeddingInputError("At least one text is required")
        validated = list(texts)
        if any(not isinstance(text, str) or not text.strip() for text in validated):
            raise EmptyEmbeddingInputError("Embedding text must not be blank")
        return validated

    @staticmethod
    def _validate_embedding_dimensions(embeddings: Sequence[Sequence[float]]) -> None:
        if not embeddings or not embeddings[0]:
            raise InvalidEmbeddingResponseError("Embedding vectors must not be empty")
        expected_dimension = len(embeddings[0])
        for embedding in embeddings:
            if len(embedding) != expected_dimension:
                raise InvalidEmbeddingResponseError(
                    "Embedding vectors have inconsistent dimensions"
                )
            if any(not math.isfinite(value) for value in embedding):
                raise InvalidEmbeddingResponseError(
                    "Embedding vectors contain non-finite values"
                )
