"""Gemini generation adapter. Only prompt messages cross the provider boundary."""

import time
from typing import Any

from langchain_core.messages import AIMessage
from langchain_google_genai import ChatGoogleGenerativeAI
from langsmith import tracing_context

from app.core.config import Settings
from app.services.advisor.errors import (
    AdvisorAuthenticationError,
    AdvisorProviderUnavailableError,
    BlockedAdvisorResponseError,
    EmptyFinalContentError,
    MalformedAdvisorResponseError,
)
from app.services.advisor.generation import GenerationDiagnostics, InspectedGeneration
from app.services.advisor.gemini_retry import GeminiRetryRunner
from app.services.advisor.prompts import HEALTH_ADVISOR_PROMPT
from app.services.advisor.validation import ensure_response_clean


BLOCKED_FINISH_REASONS = {
    "SAFETY", "BLOCKLIST", "PROHIBITED_CONTENT", "SPII", "RECITATION",
}


class LangChainGeminiAnswerGenerator:
    def __init__(self, model: Any, *, retry_runner: GeminiRetryRunner | None = None) -> None:
        self._model = model
        self._retry_runner = retry_runner or GeminiRetryRunner()
        self._last_diagnostics: GenerationDiagnostics | None = None

    @property
    def last_diagnostics(self) -> GenerationDiagnostics | None:
        return self._last_diagnostics

    @property
    def last_provider_metrics(self) -> dict[str, Any] | None:
        return self._retry_runner.last_metrics

    @classmethod
    def from_settings(cls, settings: Settings) -> "LangChainGeminiAnswerGenerator":
        key = settings.gemini_api_key
        if key is None or not key.get_secret_value().strip():
            raise AdvisorAuthenticationError(
                "Chưa cấu hình GEMINI_API_KEY trong môi trường cục bộ."
            )
        try:
            max_output_tokens = settings.llm_max_output_tokens
            generation_options: dict[str, Any] = {
                "model": settings.gemini_model,
                "api_key": key,
                "vertexai": False,
                "timeout": settings.gemini_timeout_seconds,
                # Installed SDK treats this as total attempts: one request,
                # no automatic retry, model substitution, or provider failover.
                "max_retries": 1,
                "include_thoughts": False,
            }
            if settings.gemini_model.startswith("gemini-4-"):
                # Gemini 4 Hydrogen uses fixed sampling defaults, so temperature
                # is ignored. Its HIGH default thinking level adds latency for
                # this short, evidence-grounded answer task. Thinking tokens
                # count against max_output_tokens, so reserve extra headroom;
                # otherwise "low" thinking can consume the whole answer budget
                # and finish with no final text (MAX_TOKENS, empty content).
                generation_options["thinking_level"] = "low"
                max_output_tokens += settings.gemini_thinking_headroom_tokens
            else:
                generation_options["temperature"] = settings.llm_temperature
            generation_options["max_tokens"] = max_output_tokens
            model = ChatGoogleGenerativeAI(
                **generation_options,
            )
        except Exception:
            raise AdvisorProviderUnavailableError(
                "Không thể khởi tạo provider Gemini với cấu hình hiện tại."
            ) from None
        return cls(model, retry_runner=GeminiRetryRunner(
            max_retries=settings.gemini_max_retries,
            base_seconds=settings.gemini_retry_base_seconds,
            max_delay_seconds=settings.gemini_retry_max_delay_seconds,
        ))

    def generate(self, *, question: str, evidence_context: str) -> str:
        inspected = self.inspect_generation(
            question=question, evidence_context=evidence_context
        )
        if not inspected.content:
            raise EmptyFinalContentError("Gemini không trả về câu trả lời cuối cùng.")
        ensure_response_clean(inspected.content)
        return inspected.content

    def inspect_generation(
        self, *, question: str, evidence_context: str
    ) -> InspectedGeneration:
        self._last_diagnostics = None
        self._retry_runner.last_metrics = None
        prompt_started = time.perf_counter()
        prompt = HEALTH_ADVISOR_PROMPT.invoke(
            {"question": question, "evidence_context": evidence_context}
        )
        prompt_ms = (time.perf_counter() - prompt_started) * 1000
        started = time.perf_counter()
        # Only invoke is retried. Parsing, safety and health validation stay
        # outside the runner, and every attempt receives identical messages.
        with tracing_context(enabled=False):
            response = self._retry_runner.invoke(lambda: self._model.invoke(prompt))
        round_trip_ms = (time.perf_counter() - started) * 1000
        if not isinstance(response, AIMessage):
            raise MalformedAdvisorResponseError("Gemini trả về nội dung không hợp lệ.")
        content, reasoning_present = _extract_final_content(response.content)
        metadata = response.response_metadata
        finish_reason = str(metadata.get("finish_reason") or "") or None
        usage = response.usage_metadata or {}
        self._last_diagnostics = GenerationDiagnostics(
            reasoning_present=reasoning_present,
            final_content_length=len(content),
            finish_reason=finish_reason,
            prompt_eval_count=usage.get("input_tokens"),
            eval_count=usage.get("output_tokens"),
            prompt_construction_ms=round(prompt_ms, 3),
            provider_round_trip_ms=round(round_trip_ms, 3),
        )
        feedback = metadata.get("prompt_feedback") or {}
        block_reason = feedback.get("block_reason") if isinstance(feedback, dict) else None
        if finish_reason in BLOCKED_FINISH_REASONS or block_reason not in (
            None, 0, "0", "BLOCK_REASON_UNSPECIFIED"
        ):
            raise BlockedAdvisorResponseError("Gemini đã chặn câu trả lời theo chính sách provider.")
        return InspectedGeneration(content=content, diagnostics=self._last_diagnostics)


def _extract_final_content(content: object) -> tuple[str, bool]:
    if isinstance(content, str):
        return content.strip(), False
    if not isinstance(content, list):
        raise MalformedAdvisorResponseError("Gemini trả về định dạng không hợp lệ.")
    text_parts = []
    reasoning_present = False
    for block in content:
        if isinstance(block, str):
            text_parts.append(block)
        elif isinstance(block, dict):
            if block.get("type") in {"thinking", "reasoning"} or block.get("thought"):
                reasoning_present = True
            elif block.get("type") == "text" and isinstance(block.get("text"), str):
                text_parts.append(block["text"])
            else:
                raise MalformedAdvisorResponseError("Gemini trả về block nội dung không hỗ trợ.")
        else:
            raise MalformedAdvisorResponseError("Gemini trả về block nội dung không hợp lệ.")
    return "".join(text_parts).strip(), reasoning_present
