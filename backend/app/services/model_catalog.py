"""Discover and validate generation models available to the chat application."""

import logging
import time
from threading import Lock
from typing import Literal

import httpx
from pydantic import BaseModel, ConfigDict, ValidationError

from app.core.config import Settings
from app.services.advisor.errors import AdvisorModelUnavailableError


logger = logging.getLogger(__name__)

OLLAMA_MODELS_TO_HIDE = {
    "qwen3:4b": (
        "Qwen3 4B exhausts its reasoning budget before the answer; "
        "select qwen3:4b-instruct."
    ),
    "qwen3:4b-thinking": (
        "Qwen3 4B exhausts its reasoning budget before the answer; "
        "select qwen3:4b-instruct."
    ),
}


class ChatModelOption(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str
    name: str
    provider: Literal["gemini", "ollama"]
    available: bool
    reason: str | None = None


class _OllamaModel(BaseModel):
    model_config = ConfigDict(extra="ignore")

    name: str | None = None
    model: str | None = None


class _OllamaTagsResponse(BaseModel):
    model_config = ConfigDict(extra="ignore")

    models: list[_OllamaModel]


def model_id(provider: str, name: str) -> str:
    return f"{provider}:{name}"


def default_model_id(settings: Settings) -> str:
    name = settings.gemini_model if settings.llm_provider == "gemini" else settings.llm_model
    return model_id(settings.llm_provider, name)


_CATALOG_CACHE: dict[tuple[object, ...], tuple[float, tuple[ChatModelOption, ...]]] = {}
_CATALOG_CACHE_LOCK = Lock()


def clear_model_catalog_cache() -> None:
    """Drop cached discovery; used by tests and after installing a model."""
    with _CATALOG_CACHE_LOCK:
        _CATALOG_CACHE.clear()


def _catalog_cache_key(settings: Settings) -> tuple[object, ...]:
    return (
        settings.ollama_base_url,
        settings.llm_provider,
        settings.llm_model,
        settings.gemini_model,
        bool(
            settings.gemini_api_key is not None
            and settings.gemini_api_key.get_secret_value().strip()
        ),
    )


def list_chat_models(settings: Settings) -> tuple[ChatModelOption, ...]:
    """Return the chat catalog, reusing a short-lived discovery result."""
    ttl = settings.model_catalog_cache_seconds
    cache_key = _catalog_cache_key(settings)
    if ttl > 0:
        with _CATALOG_CACHE_LOCK:
            cached = _CATALOG_CACHE.get(cache_key)
        if cached is not None and time.monotonic() - cached[0] < ttl:
            return cached[1]
    discovered = _discover_chat_models(settings)
    if ttl > 0 and any(option.provider == "ollama" for option in discovered):
        with _CATALOG_CACHE_LOCK:
            _CATALOG_CACHE[cache_key] = (time.monotonic(), discovered)
    return discovered


def _discover_chat_models(settings: Settings) -> tuple[ChatModelOption, ...]:
    options: list[ChatModelOption] = []
    gemini_configured = (
        settings.gemini_api_key is not None
        and bool(settings.gemini_api_key.get_secret_value().strip())
    )
    options.append(
        ChatModelOption(
            id=model_id("gemini", settings.gemini_model),
            name=f"Gemini · {settings.gemini_model}",
            provider="gemini",
            available=gemini_configured,
            reason=None if gemini_configured else "Chưa cấu hình GEMINI_API_KEY.",
        )
    )

    ollama_unavailable_reason: str | None = None
    try:
        response = httpx.get(
            f"{settings.ollama_base_url.rstrip('/')}/api/tags",
            timeout=3.0,
        )
        response.raise_for_status()
        tags = _OllamaTagsResponse.model_validate(response.json())
    except (httpx.HTTPError, ValidationError, ValueError) as exc:
        logger.info("Ollama model discovery failed (error_type=%s).", type(exc).__name__)
        tags = _OllamaTagsResponse(models=[])
        ollama_unavailable_reason = "Không kết nối được Ollama."

    ollama_models = sorted(
        {
            model_name
            for item in tags.models
            for model_name in (item.name, item.model)
            if model_name
            and not _is_embedding_model(model_name)
            and model_name not in OLLAMA_MODELS_TO_HIDE
        }
    )
    configured_model = settings.llm_model
    if (
        configured_model not in ollama_models
        and configured_model not in OLLAMA_MODELS_TO_HIDE
    ):
        configured_reason = ollama_unavailable_reason or (
            f"Chưa cài model. Chạy `ollama pull {configured_model}`."
        )
        options.append(
            ChatModelOption(
                id=model_id("ollama", configured_model),
                name=f"Ollama · {configured_model}",
                provider="ollama",
                available=False,
                reason=configured_reason,
            )
        )
    options.extend(
        ChatModelOption(
            id=model_id("ollama", name),
            name=f"Ollama · {name}",
            provider="ollama",
            available=True,
        )
        for name in ollama_models
    )
    return tuple(options)


def resolve_chat_model(settings: Settings, requested_id: str | None) -> ChatModelOption:
    if requested_id is None:
        provider = settings.llm_provider
        name = settings.gemini_model if provider == "gemini" else settings.llm_model
        return ChatModelOption(
            id=default_model_id(settings),
            name=name,
            provider=provider,
            available=True,
        )
    if requested_id.startswith("gemini:"):
        configured_id = model_id("gemini", settings.gemini_model)
        if requested_id != configured_id:
            raise AdvisorModelUnavailableError("Mô hình đã chọn không được hỗ trợ.")
        if (
            settings.gemini_api_key is None
            or not settings.gemini_api_key.get_secret_value().strip()
        ):
            raise AdvisorModelUnavailableError("Chưa cấu hình GEMINI_API_KEY.")
        return ChatModelOption(
            id=configured_id,
            name=settings.gemini_model,
            provider="gemini",
            available=True,
        )
    if not requested_id.startswith("ollama:"):
        raise AdvisorModelUnavailableError("Mô hình đã chọn không được hỗ trợ.")
    requested_name = requested_id.removeprefix("ollama:")
    if requested_name in OLLAMA_MODELS_TO_HIDE:
        raise AdvisorModelUnavailableError(
            "Qwen3 4B cũ đã bị loại khỏi danh sách; hãy dùng qwen3:4b-instruct."
        )
    option = next(
        (item for item in list_chat_models(settings) if item.id == requested_id),
        None,
    )
    if option is None:
        raise AdvisorModelUnavailableError("Mô hình đã chọn không được hỗ trợ.")
    if not option.available:
        raise AdvisorModelUnavailableError(
            option.reason or "Mô hình đã chọn hiện không khả dụng."
        )
    return option


def _is_embedding_model(name: str) -> bool:
    normalized = name.casefold()
    return "embed" in normalized or "rerank" in normalized
