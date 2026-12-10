"""Local embedding provider services."""

from app.services.embedding.base import EmbeddingService
from app.services.embedding.ollama import OllamaEmbeddingService

__all__ = ["EmbeddingService", "OllamaEmbeddingService"]
