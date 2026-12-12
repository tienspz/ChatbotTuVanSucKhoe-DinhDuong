from dataclasses import dataclass
from typing import Any, Protocol

import httpx
from langchain_core.messages import AIMessage
from langchain_ollama import ChatOllama
from ollama import RequestError, ResponseError

from app.core.config import Settings
from app.services.advisor.errors import (
    AdvisorProviderUnavailableError,
    AdvisorTimeoutError,
    EmptyFinalContentError,
    MalformedAdvisorResponseError,
)
from app.services.advisor.prompts import HEALTH_ADVISOR_PROMPT
from app.services.advisor.validation import ensure_response_clean


class AnswerGenerator(Protocol):
    def generate(self, *, question: str, evidence_context: str) -> str: ...


@dataclass(frozen=True)
class GenerationDiagnostics:
    """Safe Ollama metadata; it deliberately excludes reasoning text."""

    reasoning_present: bool
    final_content_length: int
    finish_reason: str | None = None
    prompt_eval_count: int | None = None
    eval_count: int | None = None
    total_duration_ns: int | None = None
    load_duration_ns: int | None = None
    prompt_eval_duration_ns: int | None = None
    eval_duration_ns: int | None = None
    prompt_construction_ms: float | None = None
    provider_round_trip_ms: float | None = None


@dataclass(frozen=True)
class InspectedGeneration:
    content: str
    diagnostics: GenerationDiagnostics


class LangChainOllamaAnswerGenerator:
    """LangChain adapter that separates Qwen reasoning from final content."""

    def __init__(self, chain: Any) -> None:
        self._chain = chain
        self._last_diagnostics: GenerationDiagnostics | None = None

    @property
    def last_diagnostics(self) -> GenerationDiagnostics | None:
        return self._last_diagnostics

    @classmethod
    def from_settings(
        cls,
        settings: Settings,
        *,
        reasoning: bool | str | None = False,
    ) -> "LangChainOllamaAnswerGenerator":
        if settings.llm_provider != "ollama":
            raise ValueError(f"Unsupported LLM provider: {settings.llm_provider}")
        model = ChatOllama(
            model=settings.llm_model,
            base_url=settings.ollama_base_url,
            temperature=settings.llm_temperature,
            num_predict=settings.llm_max_output_tokens,
            num_ctx=settings.ollama_num_ctx,
            # ``reasoning`` maps to Ollama's request-level ``think`` field.
            # The production default preserves the Phase 4.7 separation; an
            # explicit override is used only by controlled model benchmarks.
            reasoning=reasoning,
            validate_model_on_init=False,
            keep_alive=settings.ollama_keep_alive,
            client_kwargs={"timeout": settings.llm_request_timeout_seconds},
        )
        return cls(HEALTH_ADVISOR_PROMPT | model)

    def generate(self, *, question: str, evidence_context: str) -> str:
        inspected = self.inspect_generation(
            question=question,
            evidence_context=evidence_context,
        )
        if not inspected.content:
            raise EmptyFinalContentError(
                "Mô hình ngôn ngữ không trả về nội dung trả lời cuối cùng."
            )
        ensure_response_clean(inspected.content)
        return inspected.content

    def inspect_generation(
        self, *, question: str, evidence_context: str
    ) -> InspectedGeneration:
        """Invoke Qwen while retaining only safe response metadata."""
        self._last_diagnostics = None
        try:
            response = self._chain.invoke(
                {"question": question, "evidence_context": evidence_context}
            )
        except (TimeoutError, httpx.TimeoutException) as exc:
            raise AdvisorTimeoutError(
                "Dịch vụ tạo câu trả lời đã quá thời gian chờ."
            ) from exc
        except (RequestError, ResponseError, httpx.HTTPError, ConnectionError) as exc:
            raise AdvisorProviderUnavailableError(
                "Không thể kết nối tới mô hình ngôn ngữ cục bộ."
            ) from exc
        if not isinstance(response, AIMessage):
            raise MalformedAdvisorResponseError(
                "Mô hình ngôn ngữ trả về nội dung không hợp lệ."
            )
        content = response.content.strip() if isinstance(response.content, str) else ""
        metadata = response.response_metadata
        diagnostics = GenerationDiagnostics(
            reasoning_present=bool(
                response.additional_kwargs.get("reasoning_content")
            ),
            final_content_length=len(content),
            finish_reason=_optional_text(metadata.get("done_reason")),
            prompt_eval_count=_optional_int(metadata.get("prompt_eval_count")),
            eval_count=_optional_int(metadata.get("eval_count")),
            total_duration_ns=_optional_int(metadata.get("total_duration")),
            load_duration_ns=_optional_int(metadata.get("load_duration")),
            prompt_eval_duration_ns=_optional_int(
                metadata.get("prompt_eval_duration")
            ),
            eval_duration_ns=_optional_int(metadata.get("eval_duration")),
        )
        self._last_diagnostics = diagnostics
        return InspectedGeneration(content=content, diagnostics=diagnostics)


def _optional_text(value: object) -> str | None:
    return str(value) if value is not None else None


def _optional_int(value: object) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None
