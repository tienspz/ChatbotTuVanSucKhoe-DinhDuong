import logging
import threading
import time
from contextlib import asynccontextmanager
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware

from app.api.router import api_router
from app.core.config import Settings, load_settings
from app.core.logging import configure_logging
from app.api.errors import advisor_error_handler, request_validation_handler
from app.services.application_database import (
    ApplicationDatabase,
    ApplicationDatabaseError,
)
from app.services.advisor.errors import AdvisorError
from app.services.chat import ChatApplicationService


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create the FastAPI application with explicit configuration."""
    app_settings = settings or load_settings()
    configure_logging(app_settings.log_level)

    @asynccontextmanager
    async def lifespan(_application: FastAPI):
        if app_settings.app_env != "test":
            try:
                ApplicationDatabase(
                    app_settings.application_database_path
                ).purge_expired_chat_logs()
            except ApplicationDatabaseError as exc:
                logging.getLogger("app.database").error(
                    "Application database initialization failed (error_type=%s).",
                    type(exc).__name__,
                )
                raise RuntimeError(
                    "Local application database initialization failed."
                ) from exc
        yield

    application = FastAPI(
        title=app_settings.app_name,
        version=app_settings.app_version,
        lifespan=lifespan,
    )
    application.state.settings = app_settings
    application.state.chat_service = ChatApplicationService(app_settings)
    application.add_exception_handler(AdvisorError, advisor_error_handler)
    application.add_exception_handler(RequestValidationError, request_validation_handler)

    @application.middleware("http")
    async def request_context(request: Request, call_next):
        request_id = str(uuid4())
        request.state.request_id = request_id
        started = time.perf_counter()
        try:
            response = await call_next(request)
        except Exception as exc:
            request.state.error_category = "internal"
            logging.getLogger("app.api").error(
                "Unhandled request failure request_id=%s error_type=%s",
                request_id,
                type(exc).__name__,
            )
            response = JSONResponse(status_code=500, content={"detail": "Hệ thống gặp lỗi xử lý. Vui lòng thử lại sau."})
        response.headers["X-Request-ID"] = request_id
        logging.getLogger("app.api").info(
            "request_id=%s route=%s provider=%s status=%s latency_ms=%.3f error=%s",
            request_id, getattr(request.state, "route_type", None),
            getattr(request.state, "provider", None), response.status_code,
            (time.perf_counter() - started) * 1000,
            getattr(request.state, "error_category", None),
        )
        return response

    if app_settings.cors_origins:
        application.add_middleware(
            CORSMiddleware,
            allow_origins=app_settings.cors_origins,
            allow_origin_regex=r"^http://(localhost|127\.0\.0\.1):[0-9]+$",
            allow_credentials=False,
            allow_methods=["GET", "POST", "PATCH", "DELETE"],
            allow_headers=["Content-Type"],
            expose_headers=["X-Request-ID"],
        )

    application.include_router(api_router)
    if app_settings.warmup_on_startup and app_settings.app_env != "test":
        _start_warm_up(application.state.chat_service)
    return application


def _start_warm_up(service: ChatApplicationService) -> None:
    """Warm up in the background so startup stays fast and the first chat is warm."""
    logger = logging.getLogger("app.warmup")

    def run() -> None:
        started = time.perf_counter()
        try:
            service.warm_up()
        except Exception as exc:
            logger.warning(
                "Startup warm-up skipped (error_type=%s).", type(exc).__name__
            )
            return
        logger.info(
            "Startup warm-up completed in %.0f ms.",
            (time.perf_counter() - started) * 1000,
        )

    threading.Thread(target=run, name="chat-warmup", daemon=True).start()


app = create_app()
