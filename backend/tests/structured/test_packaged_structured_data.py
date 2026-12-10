from app.core.config import Settings
from app.services.chat import ChatApplicationService
from app.services.routing.models import QueryRoute


class EmptyPdfRetrieval:
    def __init__(self) -> None:
        self.queries: list[str] = []

    def search(self, query: str, **kwargs: object) -> tuple[()]:
        self.queries.append(query)
        return ()


def test_chat_service_uses_only_pdf_retrieval_for_food_questions(monkeypatch) -> None:
    retrieval = EmptyPdfRetrieval()
    monkeypatch.setattr(
        "app.services.chat.LazyRetrievalService",
        lambda settings: retrieval,
    )
    settings = Settings(_env_file=None, app_env="test")
    service = ChatApplicationService(settings)

    response = service.answer("100 g gạo tẻ có bao nhiêu kcal?")

    assert response.route == QueryRoute.RAG_HEALTH
    assert retrieval.queries
    assert service.advisor is not None
    assert service.advisor._structured is None
