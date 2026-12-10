import pytest
from langchain_core.messages import AIMessage

from app.services.advisor.errors import MalformedAdvisorResponseError
from app.services.retrieval.query_translation import (
    QUERY_TRANSLATION_PROMPT,
    QueryTranslationService,
)


class FakeTranslationModel:
    def __init__(self, content: str) -> None:
        self.content = content
        self.calls = 0

    def __call__(self, messages: object) -> AIMessage:
        self.calls += 1
        return AIMessage(content=self.content)


def test_translation_returns_other_language_only_and_caches_repeated_queries() -> None:
    model = FakeTranslationModel('"How can I increase dietary fiber?"')
    service = QueryTranslationService(model)

    first = service.translate("Tôi muốn ăn thêm chất xơ")
    second = service.translate("Tôi muốn ăn thêm chất xơ")

    assert first == "How can I increase dietary fiber?"
    assert second == first
    assert model.calls == 1


def test_translation_rejects_empty_provider_response() -> None:
    service = QueryTranslationService(FakeTranslationModel(" "))

    with pytest.raises(MalformedAdvisorResponseError, match="bản dịch không hợp lệ"):
        service.translate("How do I reduce salt?")


def test_translation_prompt_supports_both_directions_without_answering() -> None:
    prompt = QUERY_TRANSLATION_PROMPT.messages[0].prompt.template

    assert "tiếng Việt" in prompt
    assert "tiếng Anh" in prompt
    assert "không trả lời câu hỏi" in prompt
