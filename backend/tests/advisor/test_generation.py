import httpx
import pytest
from langchain_core.messages import AIMessage

from app.services.advisor.errors import (
    AdvisorProviderUnavailableError,
    AdvisorTimeoutError,
    EmptyFinalContentError,
    MalformedAdvisorResponseError,
)
from app.services.advisor.generation import LangChainOllamaAnswerGenerator
from app.core.config import Settings


class FakeChain:
    def __init__(self, result: object = "Câu trả lời", error: Exception | None = None):
        self.result = result
        self.error = error
        self.payload: dict[str, str] | None = None

    def invoke(self, payload: dict[str, str]) -> object:
        self.payload = payload
        if self.error:
            raise self.error
        return self.result


def test_factory_forwards_official_ollama_reasoning_control() -> None:
    generator = LangChainOllamaAnswerGenerator.from_settings(
        Settings(_env_file=None, llm_provider="ollama"), reasoning=False
    )

    assert generator._chain.last.reasoning is False


def test_ollama_factory_defaults_to_non_thinking_instruction_mode() -> None:
    generator = LangChainOllamaAnswerGenerator.from_settings(
        Settings(_env_file=None, llm_provider="ollama", llm_model="qwen3:4b-instruct")
    )

    assert generator._chain.last.reasoning is False


def test_generator_passes_question_and_context_to_chain() -> None:
    chain = FakeChain(AIMessage(content="  Trả lời có căn cứ [Nguồn 1].  "))
    generator = LangChainOllamaAnswerGenerator(chain)

    answer = generator.generate(question="Câu hỏi", evidence_context="Bằng chứng")

    assert answer == "Trả lời có căn cứ [Nguồn 1]."
    assert chain.payload == {
        "question": "Câu hỏi",
        "evidence_context": "Bằng chứng",
    }


@pytest.mark.parametrize(
    "response", [AIMessage(content=""), AIMessage(content="   "), None, 42]
)
def test_malformed_response_is_rejected(response: object) -> None:
    generator = LangChainOllamaAnswerGenerator(FakeChain(response))

    with pytest.raises(MalformedAdvisorResponseError):
        generator.generate(question="Q", evidence_context="E")


def test_empty_final_content_has_specific_failure_type_and_metadata() -> None:
    generator = LangChainOllamaAnswerGenerator(
        FakeChain(
            AIMessage(
                content="",
                additional_kwargs={"reasoning_content": "hidden"},
                response_metadata={"done_reason": "length", "eval_count": 768},
            )
        )
    )

    with pytest.raises(EmptyFinalContentError):
        generator.generate(question="Q", evidence_context="E")

    assert generator.last_diagnostics is not None
    assert generator.last_diagnostics.reasoning_present is True
    assert generator.last_diagnostics.final_content_length == 0
    assert generator.last_diagnostics.finish_reason == "length"
    assert generator.last_diagnostics.eval_count == 768


@pytest.mark.parametrize(
    "response",
    [
        "<think>suy luận nội bộ</think> Câu trả lời",
        "First, I need to inspect the evidence.",
        "Let's analyze the supplied context.",
        "Okay, let's answer this.",
        "Metadata: document_id=secret",
        "Bạn là trợ lý tư vấn dinh dưỡng và sức khỏe cộng đồng.",
    ],
)
def test_internal_output_is_not_exposed(response: str) -> None:
    generator = LangChainOllamaAnswerGenerator(FakeChain(AIMessage(content=response)))

    with pytest.raises(MalformedAdvisorResponseError):
        generator.generate(question="Q", evidence_context="E")


def test_reasoning_is_recorded_only_as_safe_metadata() -> None:
    generator = LangChainOllamaAnswerGenerator(
        FakeChain(
            AIMessage(
                content="Câu trả lời [Nguồn 1].",
                additional_kwargs={"reasoning_content": "hidden reasoning"},
                response_metadata={
                    "done_reason": "stop",
                    "prompt_eval_count": 100,
                    "eval_count": 20,
                },
            )
        )
    )

    inspected = generator.inspect_generation(question="Q", evidence_context="E")

    assert inspected.content == "Câu trả lời [Nguồn 1]."
    assert inspected.diagnostics.reasoning_present is True
    assert inspected.diagnostics.finish_reason == "stop"
    assert inspected.diagnostics.prompt_eval_count == 100
    assert inspected.diagnostics.eval_count == 20
    assert "hidden reasoning" not in repr(inspected.diagnostics)


def test_timeout_is_mapped_to_domain_error() -> None:
    generator = LangChainOllamaAnswerGenerator(FakeChain(error=TimeoutError()))

    with pytest.raises(AdvisorTimeoutError):
        generator.generate(question="Q", evidence_context="E")


def test_provider_failure_is_mapped_to_domain_error() -> None:
    request = httpx.Request("POST", "http://127.0.0.1:11434/api/chat")
    generator = LangChainOllamaAnswerGenerator(
        FakeChain(error=httpx.ConnectError("unavailable", request=request))
    )

    with pytest.raises(AdvisorProviderUnavailableError):
        generator.generate(question="Q", evidence_context="E")
