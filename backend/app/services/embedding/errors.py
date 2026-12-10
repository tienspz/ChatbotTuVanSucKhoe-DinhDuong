class EmbeddingError(RuntimeError):
    """Base error for local embedding failures."""


class EmptyEmbeddingInputError(EmbeddingError):
    """Raised when embedding input is empty or blank."""


class EmbeddingProviderError(EmbeddingError):
    """Raised when the configured embedding provider fails."""


class InvalidEmbeddingResponseError(EmbeddingError):
    """Raised when a provider returns malformed embeddings."""


class EmbeddingModelNotAvailableError(EmbeddingError):
    """Raised when the configured local model is not installed."""
