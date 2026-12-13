from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.services.advisor.errors import (
    AdvisorError, AdvisorProviderUnavailableError, AdvisorRateLimitError,
    AdvisorTranslationUnavailableError,
    AdvisorRetrievalUnavailableError, AdvisorTimeoutError, MalformedAdvisorResponseError,
)


async def advisor_error_handler(request: Request, error: AdvisorError) -> JSONResponse:
    if isinstance(error, AdvisorRateLimitError):
        status, category, message = 429, "rate_limit", "Hệ thống AI đang đạt giới hạn yêu cầu. Vui lòng thử lại sau."
    elif isinstance(error, AdvisorTimeoutError):
        status, category, message = 504, "timeout", "Yêu cầu xử lý mất quá nhiều thời gian. Vui lòng thử lại."
    elif isinstance(error, AdvisorTranslationUnavailableError):
        status, category, message = (
            503,
            "translation_failed",
            "Bước dịch truy vấn không hoàn tất; ca đánh giá chưa được đo.",
        )
    elif isinstance(error, AdvisorRetrievalUnavailableError):
        status, category, message = 503, "retrieval", "Dữ liệu tra cứu đang tạm thời không khả dụng. Vui lòng thử lại sau."
    elif isinstance(error, AdvisorProviderUnavailableError):
        status, category, message = 503, "provider", "Hệ thống AI đang tạm thời bận. Vui lòng thử lại sau."
    elif isinstance(error, MalformedAdvisorResponseError):
        status, category, message = 502, "validation", "Hệ thống chưa tạo được câu trả lời an toàn. Vui lòng thử lại."
    else:
        status, category, message = 500, "internal", "Hệ thống gặp lỗi xử lý. Vui lòng thử lại sau."
    request.state.error_category = category
    return JSONResponse(status_code=status, content={"detail": message})


async def request_validation_handler(request: Request, error: RequestValidationError) -> JSONResponse:
    # Do not echo request input, raw JSON decode errors, or validation internals.
    return JSONResponse(status_code=422, content={"detail": "Dữ liệu yêu cầu không hợp lệ. Vui lòng kiểm tra câu hỏi."})
