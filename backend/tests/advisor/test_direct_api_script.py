from unittest.mock import MagicMock, patch
import pytest

from scripts.verification.test_direct_api import (
    HARDCODED_TEST_QUESTION,
    run_direct_api_test,
)


def test_hardcoded_question_is_defined():
    assert isinstance(HARDCODED_TEST_QUESTION, str)
    assert len(HARDCODED_TEST_QUESTION) > 10
    assert "khẩu phần" in HARDCODED_TEST_QUESTION.lower() or "dinh dưỡng" in HARDCODED_TEST_QUESTION.lower()


def test_simulated_errors():
    assert run_direct_api_test(test_error="quota") == 0
    assert run_direct_api_test(test_error="timeout") == 0
    assert run_direct_api_test(test_error="missing_key") == 1


@patch("scripts.verification.test_direct_api.call_gemini_direct")
def test_successful_direct_gemini_call(mock_call):
    mock_call.return_value = "Một khẩu phần cân bằng gồm ngũ cốc, đạm, rau và trái cây."
    with patch("scripts.verification.test_direct_api.load_settings") as mock_settings:
        from app.core.config import Settings
        from pydantic import SecretStr
        mock_settings.return_value = Settings(
            gemini_api_key=SecretStr("mock-key-123"),
            gemini_model="gemini-2.5-flash",
            _env_file=None,
        )
        status = run_direct_api_test(provider="gemini")
        assert status == 0
        mock_call.assert_called_once()
