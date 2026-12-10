from pathlib import Path

import pytest

from app.services.advisor.prompts import format_chat_history
from app.services.routing.service import resolve_contextual_query
from app.services.structured.factory import build_fallback_structured_query_service


MANIFEST_PATH = Path(
    "artifacts/structured_data/manifests/health-nutrition-vn.json"
)
requires_dataset = pytest.mark.skipif(
    not MANIFEST_PATH.is_file(), reason="health nutrition dataset not built yet"
)


def test_format_chat_history_with_valid_items() -> None:
    history = [
        {"role": "user", "content": "Chuối tiêu có bao nhiêu kcal?"},
        {"role": "assistant", "content": "Chuối tiêu có 89 kcal."},
    ]

    formatted = format_chat_history(history)

    assert "[Lịch sử hội thoại trước đó]" in formatted
    assert "Người dùng: Chuối tiêu có bao nhiêu kcal?" in formatted
    assert "Trợ lý: Chuối tiêu có 89 kcal." in formatted


def test_format_chat_history_empty() -> None:
    assert format_chat_history([]) == ""
    assert format_chat_history(None) == ""


def test_resolve_contextual_query_with_food_name() -> None:
    history = [
        {"role": "user", "content": "Chuối tiêu có bao nhiêu kcal?"},
        {"role": "assistant", "content": "Chuối tiêu (F016) có 89 kcal."},
    ]

    resolved = resolve_contextual_query(
        "Thực phẩm này có bao nhiêu kcal?",
        history,
        known_foods=["Chuối tiêu", "Gạo tẻ"],
    )

    assert "Chuối tiêu" in resolved or "F016" in resolved


def test_resolve_contextual_query_leaves_independent_query_unchanged() -> None:
    history = [
        {"role": "user", "content": "Chuối tiêu có bao nhiêu kcal?"},
    ]

    resolved = resolve_contextual_query(
        "Chế độ ăn cho người tiểu đường là gì?",
        history,
        known_foods=["Chuối tiêu"],
    )

    assert resolved == "Chế độ ăn cho người tiểu đường là gì?"


@requires_dataset
def test_structured_query_service_with_history() -> None:
    service = build_fallback_structured_query_service(
        manifest_path=MANIFEST_PATH
    )

    history = [
        {"role": "user", "content": "Chuối tiêu có bao nhiêu kcal?"},
        {"role": "assistant", "content": "Chuối tiêu (F016) có 89 kcal."},
    ]

    result = service.query("Thực phẩm này có bao nhiêu đạm?", history=history)

    assert result.route.value == "STRUCTURED_NUTRITION"
    assert result.data is not None
    assert result.data["food_code"] == "F016"
