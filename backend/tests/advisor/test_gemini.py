import httpx
import pytest
from langchain_core.messages import AIMessage
from langchain_google_genai.chat_models import (
    GoogleAuthenticationError, GoogleModelNotFoundError, GoogleRateLimitError,
)
from pydantic import SecretStr

from app.core.config import Settings
from app.services.advisor.errors import (
    AdvisorAuthenticationError, AdvisorModelUnavailableError,
    AdvisorProviderUnavailableError, AdvisorRateLimitError, AdvisorTimeoutError,
    BlockedAdvisorResponseError, EmptyFinalContentError, MalformedAdvisorResponseError,
)
from app.services.advisor.gemini import LangChainGeminiAnswerGenerator
from app.services.advisor.providers import build_answer_generator
from app.services.advisor.generation import LangChainOllamaAnswerGenerator


class FakeModel:
    def __init__(self, response=None, error=None):
        self.response = response
        self.error = error
        self.prompt = None
        self.calls = 0

    def invoke(self, prompt):
        self.prompt = prompt
        self.calls += 1
        if self.error:
            raise self.error
        return self.response


def test_gemini_uses_identical_prompt_and_only_question_selected_evidence():
    model = FakeModel(AIMessage(content="Gạo tẻ có 344 kcal [Nguồn 1]."))
    generator = LangChainGeminiAnswerGenerator(model)
    answer = generator.generate(
        question="100 g gạo tẻ có bao nhiêu kcal?", evidence_context="Gạo tẻ: 344 kcal."
    )
    messages = model.prompt.to_messages()
    assert len(messages) == 2
    assert "Chỉ trả lời bằng bằng chứng" in messages[0].content
    assert "100 g gạo tẻ có bao nhiêu kcal?" in messages[1].content
    assert "Gạo tẻ: 344 kcal." in messages[1].content
    assert answer == "Gạo tẻ có 344 kcal [Nguồn 1]."


def test_text_blocks_separate_reasoning_and_never_store_thoughts():
    generator = LangChainGeminiAnswerGenerator(FakeModel(AIMessage(content=[
        {"type": "thinking", "thinking": "private internal thought"},
        {"type": "text", "text": "Trả lời [Nguồn 1]."},
    ])))
    result = generator.inspect_generation(question="Q", evidence_context="E")
    assert result.content == "Trả lời [Nguồn 1]."
    assert result.diagnostics.reasoning_present
    assert "private internal thought" not in repr(result)


@pytest.mark.parametrize("response", [None, 42])
def test_gemini_malformed_message_is_rejected(response):
    with pytest.raises(MalformedAdvisorResponseError):
        LangChainGeminiAnswerGenerator(FakeModel(response)).generate(
            question="Q", evidence_context="E"
        )


def test_gemini_empty_response_is_typed():
    with pytest.raises(EmptyFinalContentError):
        LangChainGeminiAnswerGenerator(FakeModel(AIMessage(content=""))).generate(
            question="Q", evidence_context="E"
        )


def test_gemini_safety_block_is_typed():
    with pytest.raises(BlockedAdvisorResponseError):
        LangChainGeminiAnswerGenerator(FakeModel(AIMessage(
            content="", response_metadata={"finish_reason": "SAFETY"}
        ))).generate(question="Q", evidence_context="E")


@pytest.mark.parametrize("unsafe", [
    "First, I need to inspect [Nguồn 1].",
    "Xem https://fabricated.invalid [Nguồn 1].",
    "Metadata: document_id=internal [Nguồn 1].",
])
def test_gemini_uses_unchanged_cleanliness_guard(unsafe):
    with pytest.raises(MalformedAdvisorResponseError):
        LangChainGeminiAnswerGenerator(FakeModel(AIMessage(content=unsafe))).generate(
            question="Q", evidence_context="E"
        )


@pytest.mark.parametrize("error, expected", [
    (GoogleAuthenticationError("secret raw error"), AdvisorAuthenticationError),
    (GoogleRateLimitError("secret raw error"), AdvisorRateLimitError),
    (GoogleModelNotFoundError("secret raw error"), AdvisorModelUnavailableError),
    (httpx.ReadTimeout("secret raw error"), AdvisorTimeoutError),
    (httpx.ConnectError("secret raw error"), AdvisorProviderUnavailableError),
    (RuntimeError("secret raw error"), AdvisorProviderUnavailableError),
])
def test_provider_errors_are_sanitized_and_not_retried(error, expected):
    model = FakeModel(error=error)
    with pytest.raises(expected) as captured:
        LangChainGeminiAnswerGenerator(model).generate(question="Q", evidence_context="E")
    assert "secret raw error" not in str(captured.value)
    assert captured.value.__suppress_context__
    assert model.calls == 1


def test_factory_keeps_ollama_and_selects_gemini_without_network():
    assert isinstance(build_answer_generator(Settings(_env_file=None)), LangChainOllamaAnswerGenerator)
    settings = Settings(
        _env_file=None, llm_provider="gemini", gemini_api_key=SecretStr("test-key"),
        gemini_model="gemini-4-hydrogen",
    )
    generator = build_answer_generator(settings)
    assert isinstance(generator, LangChainGeminiAnswerGenerator)
    assert generator._model.model == settings.gemini_model
    assert generator._model.vertexai is False
    assert generator._model.max_output_tokens == 768 + 2048
    assert generator._model.timeout == 60
    assert generator._model.max_retries == 1
    assert generator._model.include_thoughts is False
    assert generator._model.reasoning_effort == "low"
    assert generator._model.temperature is None
    assert "test-key" not in repr(settings)
    assert "gemini_api_key" not in settings.model_dump()


def test_gemini_thinking_headroom_only_applies_to_gemini_4_models():
    settings = Settings(
        _env_file=None,
        llm_provider="gemini",
        gemini_api_key=SecretStr("test-key"),
        gemini_model="gemini-4-hydrogen",
        llm_max_output_tokens=512,
        gemini_thinking_headroom_tokens=1024,
    )
    generator = build_answer_generator(settings)
    assert generator._model.max_output_tokens == 1536
    assert generator._model.reasoning_effort == "low"

    older = Settings(
        _env_file=None,
        llm_provider="gemini",
        gemini_api_key=SecretStr("test-key"),
        gemini_model="gemini-3.5-flash-lite",
        llm_max_output_tokens=512,
        gemini_thinking_headroom_tokens=1024,
    )
    older_generator = build_answer_generator(older)
    assert older_generator._model.max_output_tokens == 512
    assert older_generator._model.reasoning_effort is None
    assert older_generator._model.temperature == 0.0


def test_missing_api_key_fails_before_network():
    with pytest.raises(AdvisorAuthenticationError):
        build_answer_generator(Settings(_env_file=None, llm_provider="gemini"))
