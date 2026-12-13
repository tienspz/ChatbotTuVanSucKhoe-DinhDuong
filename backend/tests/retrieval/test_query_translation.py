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


def test_translation_cache_persists_across_service_instances(tmp_path) -> None:
    model = FakeTranslationModel('"How can I increase dietary fiber?"')
    cache_path = tmp_path / "translations.sqlite3"
    service = QueryTranslationService(
        model,
        model_name="translator-v1",
        cache_path=cache_path,
    )

    first = service.translate("Tôi muốn ăn thêm chất xơ")
    second_model = FakeTranslationModel("should not be used")
    second_service = QueryTranslationService(
        second_model,
        model_name="translator-v1",
        cache_path=cache_path,
    )
    second = second_service.translate("Tôi muốn ăn thêm chất xơ")

    assert first == "How can I increase dietary fiber?"
    assert second == first
    assert model.calls == 1
    assert second_model.calls == 0


def test_translation_cache_is_scoped_to_model_and_prompt_version(tmp_path) -> None:
    cache_path = tmp_path / "translations.sqlite3"
    QueryTranslationService(
        FakeTranslationModel("Translation from model one"),
        model_name="model-one",
        prompt_version="prompt-v1",
        cache_path=cache_path,
    ).translate("query")

    model_two = FakeTranslationModel("Translation from model two")
    translated = QueryTranslationService(
        model_two,
        model_name="model-two",
        prompt_version="prompt-v1",
        cache_path=cache_path,
    ).translate("query")

    assert translated == "Translation from model two"
    assert model_two.calls == 1

    model_three = FakeTranslationModel("Translation from prompt two")
    translated_with_new_prompt = QueryTranslationService(
        model_three,
        model_name="model-two",
        prompt_version="prompt-v2",
        cache_path=cache_path,
    ).translate("query")

    assert translated_with_new_prompt == "Translation from prompt two"
    assert model_three.calls == 1


def test_settings_pin_translation_model_independent_of_answer_provider(
    monkeypatch, tmp_path
) -> None:
    from app.core.config import Settings
    from app.services.retrieval import query_translation

    captured = {}

    def fake_chat_ollama(**kwargs):
        captured.update(kwargs)
        return FakeTranslationModel("How do I reduce salt?")

    monkeypatch.setattr(query_translation, "ChatOllama", fake_chat_ollama)
    settings = Settings(
        _env_file=None,
        llm_provider="gemini",
        query_translation_model="pinned-translator",
        query_translation_cache_path=tmp_path / "translations.sqlite3",
    )

    service = QueryTranslationService.from_settings(settings)

    assert service.model_name == "pinned-translator"
    assert captured["model"] == "pinned-translator"


def test_translation_rejects_empty_provider_response() -> None:
    service = QueryTranslationService(FakeTranslationModel(" "))

    with pytest.raises(MalformedAdvisorResponseError, match="bản dịch không hợp lệ"):
        service.translate("How do I reduce salt?")


def test_translation_prompt_supports_both_directions_without_answering() -> None:
    prompt = QUERY_TRANSLATION_PROMPT.messages[0].prompt.template

    assert "tiếng Việt" in prompt
    assert "tiếng Anh" in prompt
    assert "không trả lời câu hỏi" in prompt
