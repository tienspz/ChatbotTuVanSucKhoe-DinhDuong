"""Deterministic easy-vs-complex routing between local Qwen and Gemini."""

from __future__ import annotations

import logging
import re
import time
from threading import Lock

import httpx

from app.core.config import Settings
from app.services.model_catalog import ChatModelOption, model_id

logger = logging.getLogger(__name__)

COMPLEX_PATTERNS = (
    r"\bso sánh\b",
    r"\bphân tích\b",
    r"\bgiải thích\b",
    r"\btại sao\b",
    r"\bvì sao\b",
    r"\bnhư thế nào\b",
    r"\bcơ chế\b",
    r"\bảnh hưởng\b",
    r"\btương tác\b",
    r"\bkết hợp\b",
    r"\bphác đồ\b",
    r"\bđiều trị\b",
    r"\bbiến chứng\b",
    r"\bbệnh nền\b",
    r"\bmang thai\b",
    r"\bthực đơn\b",
    r"\bkế hoạch\b",
    r"\bnhiều bước\b",
    r"\bđồng thời\b",
    r"\bso với\b",
    r"\bhay không\b",
    r"\bnên chọn\b",
    r"\bcó nên\b",
    r"\bnguy cơ\b",
    r"\bliều\b",
    r"\bthuốc\b",
)
COMPLEX_REGEX = re.compile("|".join(COMPLEX_PATTERNS), re.IGNORECASE)
CONDITION_REGEX = re.compile(
    r"\b(tiểu đường|đái tháo đường|huyết áp|mỡ máu|suy thận|bệnh gan|gan nhiễm mỡ|béo phì|"
    r"mang thai|thai kỳ|trẻ em|trẻ nhỏ|người cao tuổi|dị ứng|loãng xương|thiếu máu)\b",
    re.IGNORECASE,
)
ADVICE_INTENT_REGEX = re.compile(
    r"\b(nên ăn|nên kiêng|hạn chế|kiêng|thực đơn|chế độ ăn|ăn gì|uống gì|dùng gì|"
    r"bổ sung gì|liều dùng|có nên)\b",
    re.IGNORECASE,
)
SIMPLE_DEFINITION = re.compile(
    r"^\s*(bmi|chỉ số bmi|protein|chất đạm|chất béo|carbohydrate|chất xơ|vitamin|canxi|sắt|natri)"
    r"\s+(là gì|gồm những gì)\s*\??\s*$",
    re.IGNORECASE,
)
CONJUNCTION = re.compile(r"\s(và|hoặc|hay)\s", re.IGNORECASE)

_OLLAMA_CACHE: tuple[float, bool] | None = None
_OLLAMA_LOCK = Lock()
OLLAMA_CACHE_SECONDS = 30.0


def _gemini_available(settings: Settings) -> bool:
    key = settings.gemini_api_key
    return key is not None and bool(key.get_secret_value().strip())


def _ollama_available(settings: Settings) -> bool:
    global _OLLAMA_CACHE
    now = time.monotonic()
    with _OLLAMA_LOCK:
        if _OLLAMA_CACHE is not None and now - _OLLAMA_CACHE[0] < OLLAMA_CACHE_SECONDS:
            return _OLLAMA_CACHE[1]
    available = False
    try:
        response = httpx.get(
            f"{settings.ollama_base_url.rstrip('/')}/api/tags",
            timeout=1.5,
        )
        response.raise_for_status()
        payload = response.json()
        names = {
            str(item.get("name") or item.get("model") or "")
            for item in payload.get("models", [])
            if isinstance(item, dict)
        }
        available = settings.llm_model in names
    except (httpx.HTTPError, ValueError, TypeError):
        available = False
    with _OLLAMA_LOCK:
        _OLLAMA_CACHE = (time.monotonic(), available)
    return available


def classify_question(message: str) -> tuple[bool, str]:
    """Return (is_complex, reason).  Deterministic and cheap."""
    text = " ".join(message.split())
    if SIMPLE_DEFINITION.match(text):
        return False, "simple_definition"
    if len(text) > 260:
        return True, "long_question"
    if text.count("?") >= 2:
        return True, "multiple_questions"
    match = COMPLEX_REGEX.search(text)
    if match:
        return True, f"complex_keyword:{match.group(0).casefold()}"
    if CONDITION_REGEX.search(text) and ADVICE_INTENT_REGEX.search(text):
        return True, "condition_specific_advice"
    if CONJUNCTION.search(text) and len(text) > 120:
        return True, "multiple_conditions"
    return False, "short_single_intent"


def select_auto_model(
    settings: Settings,
    message: str,
) -> ChatModelOption:
    """Pick Gemini for complex questions, local Qwen for easy ones."""
    complex_question, reason = classify_question(message)
    ollama_ok = _ollama_available(settings)
    gemini_ok = _gemini_available(settings)
    provider = "gemini" if complex_question else "ollama"
    if provider == "gemini" and not gemini_ok:
        provider = "ollama"
        reason += ";gemini_unavailable"
    if provider == "ollama" and not ollama_ok and gemini_ok:
        provider = "gemini"
        reason += ";ollama_unavailable"
    model = settings.gemini_model if provider == "gemini" else settings.llm_model
    logger.info(
        "Auto model route provider=%s model=%s reason=%s complex=%s ollama=%s gemini=%s",
        provider,
        model,
        reason,
        complex_question,
        ollama_ok,
        gemini_ok,
    )
    return ChatModelOption(
        id=model_id(provider, model),
        name=model,
        provider=provider,
        available=True,
    )
