"""Bounded transport-only retry; never retries response validation or changes models."""

import logging
import math
import time
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import Any, Callable

import httpx
try:
    import httpx2
except ImportError:  # pragma: no cover - google-genai 3.x requires httpx2
    httpx2 = None  # type: ignore[assignment]
from google.genai.errors import APIError
from langchain_google_genai.chat_models import (
    GoogleAuthenticationError, GoogleInvalidRequestError,
    GoogleModelNotFoundError, GooglePermissionDeniedError, GoogleRateLimitError,
)

from app.services.advisor.errors import (
    AdvisorAuthenticationError, AdvisorInvalidRequestError,
    AdvisorModelUnavailableError, AdvisorProviderUnavailableError,
    AdvisorRateLimitError, AdvisorTimeoutError,
)

logger = logging.getLogger(__name__)

# google-genai 3.x transports requests with httpx2 by default. Its timeout and
# transport classes are separate from httpx's, so inspect both namespaces.
_TIMEOUT_ERRORS: tuple[type[BaseException], ...] = tuple(
    cls
    for cls in (
        TimeoutError,
        getattr(httpx, "TimeoutException", None),
        getattr(httpx2, "TimeoutException", None),
    )
    if isinstance(cls, type)
)
_TRANSPORT_ERRORS: tuple[type[BaseException], ...] = tuple(
    cls
    for cls in (
        ConnectionError,
        getattr(httpx, "TransportError", None),
        getattr(httpx2, "TransportError", None),
    )
    if isinstance(cls, type)
)


@dataclass(frozen=True)
class ProviderFailure:
    category: str
    http_status: int | None
    retryable: bool
    retry_after_seconds: float | None = None
    quota_indicated: bool = False
    daily_limit_indicated: bool = False


def _valid_delay(value: object) -> float | None:
    try:
        delay = float(str(value).removesuffix("s"))
    except (ValueError, TypeError):
        return None
    return delay if math.isfinite(delay) and delay >= 0 else None


def _retry_delay(error: APIError) -> float | None:
    response = getattr(error, "response", None)
    headers = getattr(response, "headers", {})
    value = headers.get("retry-after")
    delay = _valid_delay(value)
    if delay is not None:
        return delay
    if value:
        try:
            date = parsedate_to_datetime(value)
            if date.tzinfo is not None:
                return max(0.0, (date - datetime.now(UTC)).total_seconds())
        except (ValueError, TypeError, OverflowError):
            pass
    payload = error.details if isinstance(error.details, dict) else {}
    error_payload = payload.get("error", payload)
    details = error_payload.get("details", []) if isinstance(error_payload, dict) else []
    if not isinstance(details, list):
        return None
    for detail in details:
        if isinstance(detail, dict) and isinstance(detail.get("@type"), str) and detail["@type"].endswith("RetryInfo"):
            delay = _valid_delay(detail.get("retryDelay"))
            if delay is not None:
                return delay
    return None


def classify_provider_error(error: Exception) -> ProviderFailure:
    # LangChain wraps client errors with ``raise ... from APIError``. Only
    # inspect the exception chain for whitelisted fields; some SDK versions
    # retain the transport error as ``__context__`` instead of ``__cause__``.
    api_error = None
    pending = [error]
    seen: set[int] = set()
    while pending and len(seen) < 10:
        current = pending.pop(0)
        if id(current) in seen:
            continue
        seen.add(id(current))
        if isinstance(current, APIError):
            api_error = current
            break
        pending.extend(
            linked for linked in (current.__cause__, current.__context__)
            if linked is not None
        )
    if api_error is not None:
        code = api_error.code
        category = {
            400: "invalid_request", 401: "authentication", 403: "authentication",
            404: "unsupported_model", 408: "timeout", 429: "rate_limit",
            500: "http_500", 502: "http_502", 503: "http_503", 504: "http_504",
        }.get(code, "provider_error")
        # API_KEY_INVALID is a provider code, never export the containing text.
        raw = str(api_error.details).casefold()
        if code == 400 and ("api_key_invalid" in raw or "api key not valid" in raw):
            category = "authentication"
        daily_limit = code == 429 and ("perday" in raw or "daily" in raw)
        return ProviderFailure(
            category, code, code in {408, 429, 500, 502, 503, 504} and not daily_limit,
            _retry_delay(api_error),
            quota_indicated=code == 429 and "quota" in raw,
            daily_limit_indicated=daily_limit,
        )
    if isinstance(error, (GoogleAuthenticationError, GooglePermissionDeniedError)):
        return ProviderFailure("authentication", None, False)
    if isinstance(error, GoogleModelNotFoundError):
        return ProviderFailure("unsupported_model", None, False)
    if isinstance(error, GoogleInvalidRequestError):
        category = "authentication" if "API_KEY_INVALID" in str(error) or "API key not valid" in str(error) else "invalid_request"
        return ProviderFailure(category, None, False)
    if isinstance(error, GoogleRateLimitError):
        return ProviderFailure("rate_limit", 429, True)
    if isinstance(error, _TIMEOUT_ERRORS):
        return ProviderFailure("timeout", None, True)
    if isinstance(error, _TRANSPORT_ERRORS):
        return ProviderFailure("network", None, True)
    return ProviderFailure("unknown_sdk_error", None, False)


def safe_provider_error(failure: ProviderFailure) -> Exception:
    error_type = {
        "authentication": AdvisorAuthenticationError,
        "unsupported_model": AdvisorModelUnavailableError,
        "invalid_request": AdvisorInvalidRequestError,
        "rate_limit": AdvisorRateLimitError,
        "timeout": AdvisorTimeoutError,
        "http_504": AdvisorTimeoutError,
    }.get(failure.category, AdvisorProviderUnavailableError)
    return error_type("Gemini không thể hoàn thành yêu cầu; vui lòng thử lại sau.")


class GeminiRetryRunner:
    def __init__(
        self, *, max_retries: int = 0, base_seconds: float = 1,
        max_delay_seconds: float = 10, sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        if not 0 <= max_retries <= 2:
            raise ValueError("Gemini allows at most two additional attempts")
        if not all(math.isfinite(v) and 0 < v <= 30 for v in (base_seconds, max_delay_seconds)):
            raise ValueError("Retry waits must be finite, positive and bounded")
        self.max_retries = max_retries
        self.base_seconds = base_seconds
        self.max_delay_seconds = max_delay_seconds
        self.sleep = sleep
        self.last_metrics: dict[str, Any] | None = None

    def invoke(self, call: Callable[[], Any]) -> Any:
        started = time.perf_counter()
        attempts: list[dict[str, Any]] = []
        self.last_metrics = None
        for index in range(self.max_retries + 1):
            attempt_started = time.perf_counter()
            try:
                result = call()
            except Exception as error:
                failure = classify_provider_error(error)
                delay = failure.retry_after_seconds
                if delay is None:
                    delay = min(self.base_seconds * (2 ** index), self.max_delay_seconds)
                retry = failure.retryable and index < self.max_retries and delay <= self.max_delay_seconds
                logger.warning(
                    "Gemini failure category=%s HTTP=%s error_type=%s attempt=%s retry=%s",
                    failure.category, failure.http_status, type(error).__name__,
                    index + 1, retry,
                )
                attempts.append({
                    "attempt": index + 1, "success": False, **asdict(failure),
                    "latency_ms": round((time.perf_counter() - attempt_started) * 1000, 3),
                    "wait_seconds": delay if retry else 0,
                    "retry_deferred_due_to_delay_cap": failure.retryable and delay > self.max_delay_seconds,
                })
                self._record(attempts, started, success=False)
                if not retry:
                    raise safe_provider_error(failure) from None
                # A Retry-After above the cap stops safely, not an earlier retry.
                self.sleep(delay)
            else:
                attempts.append({"attempt": index + 1, "success": True,
                                 "latency_ms": round((time.perf_counter() - attempt_started) * 1000, 3)})
                self._record(attempts, started, success=True)
                return result

    def _record(self, attempts: list[dict[str, Any]], started: float, *, success: bool) -> None:
        self.last_metrics = {
            "provider_calls": len(attempts), "initial_success": success and len(attempts) == 1,
            "required_retry": len(attempts) > 1, "retries_attempted": len(attempts) - 1,
            "retry_success": success and len(attempts) > 1,
            "retry_exhausted": not success and len(attempts) == self.max_retries + 1 and attempts[-1].get("retryable", False),
            "provider_success": success,
            "latency_including_retry_ms": round((time.perf_counter() - started) * 1000, 3),
            "attempts": list(attempts),
        }
