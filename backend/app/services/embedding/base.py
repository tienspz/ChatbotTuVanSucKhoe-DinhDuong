from typing import Protocol, Sequence


class EmbeddingService(Protocol):
    """Small provider boundary used by indexing and retrieval."""

    @property
    def model_name(self) -> str: ...

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]: ...

    def embed_query(self, text: str) -> list[float]: ...
