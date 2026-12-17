"""Retry transport failures only; all tests are offline with fake waits."""

import httpx
import httpx2
import pytest
from datetime import UTC, datetime, timedelta
from email.utils import format_datetime
from google.genai.errors import APIError
from langchain_core.messages import AIMessage
from langchain_google_genai.chat_models import GoogleRateLimitError

from app.core.config import Settings
from app.services.advisor.errors import AdvisorError, AdvisorProviderUnavailableError, MalformedAdvisorResponseError
from app.services.advisor.gemini import LangChainGeminiAnswerGenerator
from app.services.advisor.gemini_retry import GeminiRetryRunner, classify_provider_error
from app.services.evaluation.gemini import summarize_provider_metrics


def api_error(code, *, header=None, details=None):
    response = httpx.Response(code, headers={"Retry-After": header} if header is not None else {})
    return APIError(code, {"error": {"message": "private-api-key-and-provider-internals", "details": details or []}}, response)


@pytest.mark.parametrize("code,category,retryable", [
    (429, "rate_limit", True), (500, "http_500", True),
    (502, "http_502", True), (503, "http_503", True),
    (504, "http_504", True), (400, "invalid_request", False),
    (401, "authentication", False), (403, "authentication", False),
    (404, "unsupported_model", False), (501, "provider_error", False),
])
def test_status_classification(code, category, retryable):
    result = classify_provider_error(api_error(code))
    assert (result.http_status, result.category, result.retryable) == (code, category, retryable)
    assert "private-api-key" not in repr(result)


@pytest.mark.parametrize("error,category,retryable", [
    (httpx.ReadTimeout("secret"), "timeout", True),
    (httpx.ConnectError("secret"), "network", True),
    (httpx2.ReadTimeout("secret"), "timeout", True),
    (httpx2.ConnectError("secret"), "network", True),
    (ConnectionError("secret"), "network", True),
    (RuntimeError("secret"), "unknown_sdk_error", False),
])
def test_transport_classification(error, category, retryable):
    result = classify_provider_error(error)
    assert (result.category, result.retryable) == (category, retryable)


def test_httpx2_read_timeout_is_retried_and_recovers():
    waits = []
    runner = GeminiRetryRunner(max_retries=2, sleep=waits.append)
    calls = {"count": 0}

    def call():
        calls["count"] += 1
        if calls["count"] == 1:
            raise httpx2.ReadTimeout("secret")
        return "ok"

    assert runner.invoke(call) == "ok"
    assert waits == [1]
    assert runner.last_metrics["provider_calls"] == 2
    assert runner.last_metrics["retry_success"]


def test_wrapped_rate_error_preserves_retry_after_from_cause():
    error = GoogleRateLimitError("secret")
    error.__cause__ = api_error(429, header="3")
    result = classify_provider_error(error)
    assert result.http_status == 429
    assert result.retry_after_seconds == 3


def test_wrapped_server_error_is_classified_from_context():
    error = RuntimeError("safe wrapper")
    error.__context__ = api_error(503)

    result = classify_provider_error(error)

    assert (result.category, result.http_status, result.retryable) == (
        "http_503", 503, True
    )


def test_explicit_daily_quota_exhaustion_is_not_transient():
    failure = classify_provider_error(APIError(429, {"error": {"message": "daily quota exhausted"}}))
    assert failure.quota_indicated
    assert failure.daily_limit_indicated
    assert not failure.retryable


def test_retry_info_and_invalid_delays():
    result = classify_provider_error(api_error(503, header="NaN", details=[
        {"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "2.5s"}
    ]))
    assert result.retry_after_seconds == 2.5
    assert classify_provider_error(api_error(503, header="-1")).retry_after_seconds is None


def test_http_date_retry_after_and_invalid_key_code():
    delay = classify_provider_error(api_error(503, header=format_datetime(datetime.now(UTC) + timedelta(seconds=5)))).retry_after_seconds
    assert delay is not None and 3 < delay <= 5
    failure = classify_provider_error(APIError(400, {"error": {"message": "API_KEY_INVALID private"}}))
    assert failure.category == "authentication"
    assert not failure.retryable


def test_citation_failure_never_triggers_another_provider_call():
    from app.services.advisor.errors import CitationValidationError
    from app.services.advisor.models import EvidenceItem, EvidenceType
    from app.services.advisor.validation import validate_rag_answer
    class Model:
        calls = 0
        def invoke(self, prompt):
            self.calls += 1
            return AIMessage(content="Điểm đạt từ 5,0 [Nguồn 1, Nguồn 2].")
    model = Model()
    generator = LangChainGeminiAnswerGenerator(model, retry_runner=GeminiRetryRunner(max_retries=2))
    answer = generator.generate(question="Q", evidence_context="Điểm đạt từ 5,0.")
    with pytest.raises(CitationValidationError):
        validate_rag_answer(answer, (EvidenceItem(content="Điểm đạt từ 5,0.", evidence_type=EvidenceType.RAG_CHUNK, document_id="regulation"),))
    assert model.calls == 1


def test_terminal_provider_failure_is_not_model_refusal_in_retry_aggregate():
    runner = GeminiRetryRunner(max_retries=2, sleep=lambda _: None)
    def fail():
        raise api_error(503)
    with pytest.raises(AdvisorError):
        runner.invoke(fail)
    summary = summarize_provider_metrics([runner.last_metrics])
    assert summary["terminal_provider_error_count"] == 1
    assert summary["retry_exhaustion_count"] == 1
    assert summary["retries_attempted"] == 2


def test_three_attempt_bound_exponential_backoff_and_safe_exhaustion(caplog):
    waits = []
    runner = GeminiRetryRunner(max_retries=2, sleep=waits.append)
    def fail():
        raise api_error(503)
    with pytest.raises(AdvisorProviderUnavailableError) as captured:
        runner.invoke(fail)
    assert waits == [1, 2]
    assert runner.last_metrics["provider_calls"] == 3
    assert runner.last_metrics["retries_attempted"] == 2
    assert runner.last_metrics["retry_exhausted"]
    assert "private-api-key" not in str(captured.value)
    assert "private-api-key" not in repr(runner.last_metrics)
    assert "private-api-key" not in caplog.text
    assert captured.value.__suppress_context__


@pytest.mark.parametrize("code", [400, 401, 403, 404])
def test_permanent_error_is_never_retried(code):
    waits = []
    runner = GeminiRetryRunner(max_retries=2, sleep=waits.append)
    def fail():
        raise api_error(code)
    with pytest.raises(AdvisorError):
        runner.invoke(fail)
    assert waits == []
    assert runner.last_metrics["provider_calls"] == 1
    assert not runner.last_metrics["retry_exhausted"]


def test_retry_after_is_preferred_and_too_long_stops_without_early_retry():
    waits = []
    responses = iter([api_error(503, header="4"), "ok"])
    def call():
        result = next(responses)
        if isinstance(result, Exception):
            raise result
        return result
    runner = GeminiRetryRunner(max_retries=2, sleep=waits.append)
    assert runner.invoke(call) == "ok"
    assert waits == [4]
    assert runner.last_metrics["retry_success"]
    def too_long():
        raise api_error(429, header="120")
    with pytest.raises(AdvisorError):
        runner.invoke(too_long)
    assert runner.last_metrics["provider_calls"] == 1
    assert runner.last_metrics["attempts"][0]["retry_deferred_due_to_delay_cap"]


@pytest.mark.parametrize("response", [
    AIMessage(content="", response_metadata={"finish_reason": "SAFETY"}),
    None,
])
def test_safety_block_and_malformed_output_do_not_retry(response):
    class Model:
        calls = 0
        def invoke(self, prompt):
            self.calls += 1
            return response
    model = Model()
    generator = LangChainGeminiAnswerGenerator(model, retry_runner=GeminiRetryRunner(max_retries=2))
    with pytest.raises(MalformedAdvisorResponseError):
        generator.generate(question="Q", evidence_context="E")
    assert model.calls == 1


def test_adapter_reuses_same_prompt_then_records_retry_success():
    class Model:
        prompts = []
        def invoke(self, prompt):
            self.prompts.append(prompt)
            if len(self.prompts) == 1:
                raise api_error(503)
            return AIMessage(content="Trả lời [Nguồn 1].")
    model = Model()
    runner = GeminiRetryRunner(max_retries=2, sleep=lambda _: None)
    generator = LangChainGeminiAnswerGenerator(model, retry_runner=runner)
    assert generator.generate(question="Q", evidence_context="E") == "Trả lời [Nguồn 1]."
    assert model.prompts[0] is model.prompts[1]
    summary = summarize_provider_metrics([generator.last_provider_metrics])
    assert summary["total_provider_calls"] == 2
    assert summary["retry_success_count"] == 1
    assert summary["terminal_provider_error_count"] == 0
    assert summary["provider_error_categories"] == {"http_503": 1}


@pytest.mark.parametrize("kwargs", [
    {"gemini_max_retries": 3}, {"gemini_retry_base_seconds": 0},
    {"gemini_retry_max_delay_seconds": float("inf")},
])
def test_retry_configuration_is_bounded(kwargs):
    with pytest.raises(ValueError):
        Settings(_env_file=None, **kwargs)
