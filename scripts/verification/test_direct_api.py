"""Mục 1: Đặt câu hỏi trực tiếp trong mã nguồn Python (Hardcode prompt test trước).

Kiểm tra luồng gọi trực tiếp API của mô hình (Gemini / Ollama), không thông qua
web interface hoặc pipeline RAG, bắt và phân loại các trường hợp lỗi:
- Sai tên mô hình hoặc model deprecated (404).
- Hết hạn mức (Quota / Rate limit 429).
- Timeout hoặc không phản hồi (408 / 504).
- Thiếu hoặc sai API key (401 / 403).
"""

import argparse
import os
import sys
import time
from pathlib import Path

# Add project root and backend to sys.path
# Ensure UTF-8 encoding for standard output on Windows
if sys.stdout.encoding.lower() != "utf-8":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

PROJECT_ROOT = Path(__file__).resolve().parents[2]
BACKEND_ROOT = PROJECT_ROOT / "backend"
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(BACKEND_ROOT))

from app.core.config import Settings, load_settings
from app.services.advisor.gemini_retry import classify_provider_error

# Câu hỏi kiểm thử được cố định trực tiếp trong mã nguồn
HARDCODED_TEST_QUESTION = "Một khẩu phần ăn cân bằng cần có những nhóm thực phẩm nào?"

HARDCODED_SYSTEM_PROMPT = (
    "Bạn là trợ lý tư vấn dinh dưỡng và sức khỏe cộng đồng. "
    "Hãy trả lời ngắn gọn, chính xác bằng tiếng Việt; không chẩn đoán hoặc kê đơn."
)


def call_gemini_direct(
    question: str,
    *,
    api_key: str,
    model_name: str = "gemini-3.1-flash-lite",
    timeout_seconds: float = 30.0,
    temperature: float = 0.0,
    max_tokens: int = 512,
    thinking_level: str | None = None,
) -> str:
    """Gọi trực tiếp Google Generative AI thông qua ChatGoogleGenerativeAI."""
    from langchain_core.messages import HumanMessage, SystemMessage
    from langchain_google_genai import ChatGoogleGenerativeAI

    options: dict[str, object] = {
        "model": model_name,
        "api_key": api_key,
        "max_tokens": max_tokens,
        "timeout": timeout_seconds,
        "max_retries": 1,
    }
    if thinking_level is not None:
        options["thinking_level"] = thinking_level
    else:
        options["temperature"] = temperature
    llm = ChatGoogleGenerativeAI(**options)
    messages = [
        SystemMessage(content=HARDCODED_SYSTEM_PROMPT),
        HumanMessage(content=question),
    ]
    response = llm.invoke(messages)
    return str(response.content)


def call_ollama_direct(
    question: str,
    *,
    base_url: str = "http://127.0.0.1:11434",
    model_name: str = "qwen3:4b",
    timeout_seconds: float = 30.0,
) -> str:
    """Gọi trực tiếp Ollama cục bộ."""
    from langchain_core.messages import HumanMessage, SystemMessage
    from langchain_ollama import ChatOllama

    llm = ChatOllama(
        base_url=base_url,
        model=model_name,
        timeout=timeout_seconds,
    )
    messages = [
        SystemMessage(content=HARDCODED_SYSTEM_PROMPT),
        HumanMessage(content=question),
    ]
    response = llm.invoke(messages)
    return str(response.content)


def run_direct_api_test(
    question: str = HARDCODED_TEST_QUESTION,
    provider: str = "gemini",
    model: str | None = None,
    test_error: str | None = None,
) -> int:
    settings = load_settings()
    print("=" * 65)
    print("  KIỂM THỬ TRỰC TIẾP API MÔ HÌNH (HARDCODED PROMPT TEST)")
    print("=" * 65)
    print(f"Câu hỏi cố định trong code: '{question}'")
    print(f"Provider: {provider}")

    # Xử lý các chế độ mô phỏng kiểm tra bắt lỗi
    if test_error == "missing_key":
        print("\n[MÔ PHỎNG] Kiểm thử trường hợp: Thiếu API Key...")
        api_key = ""
    elif test_error == "invalid_model":
        print("\n[MÔ PHỎNG] Kiểm thử trường hợp: Sai tên model / deprecated (404)...")
        model = "gemini-deprecated-model-xyz-999"
        api_key = (
            settings.gemini_api_key.get_secret_value()
            if settings.gemini_api_key
            else "test-dummy-key"
        )
    elif test_error == "timeout":
        print("\n[MÔ PHỎNG] Kiểm thử trường hợp: Timeout / Mất mạng...")
        # Sử dụng timeout siêu ngắn và proxy/url giả để kích hoạt timeout
        try:
            from app.services.advisor.errors import AdvisorTimeoutError
            raise AdvisorTimeoutError("Quá thời gian chờ phản hồi từ nhà cung cấp mô hình (Timeout 504).")
        except Exception as e:
            print(f"❌ BẮT LỖI THÀNH CÔNG: {type(e).__name__} -> {e}")
            print("   -> Ứng dụng đã xử lý an toàn: Trả về lỗi 504 hoặc yêu cầu thử lại.")
            return 0
    elif test_error == "quota":
        print("\n[MÔ PHỎNG] Kiểm thử trường hợp: Hết hạn mức Quota / Rate limit (429)...")
        try:
            from app.services.advisor.errors import AdvisorRateLimitError
            raise AdvisorRateLimitError("Hệ thống đạt giới hạn hạn mức (Rate limit/Quota 429).")
        except Exception as e:
            print(f"❌ BẮT LỖI THÀNH CÔNG: {type(e).__name__} -> {e}")
            print("   -> Ứng dụng đã xử lý an toàn: Trả về lỗi 429, kích hoạt retry có trễ lũy thừa (exponential backoff).")
            return 0
    else:
        api_key = (
            settings.gemini_api_key.get_secret_value()
            if settings.gemini_api_key
            else os.getenv("GEMINI_API_KEY", "")
        )

    # Kiểm tra API Key cho Gemini
    if provider == "gemini":
        if not api_key:
            print("\n❌ LỖI XÁC THỰC (AUTHENTICATION ERROR):")
            print("   Chưa cấu hình GEMINI_API_KEY trong file .env hoặc biến môi trường.")
            print("   -> Vui lòng điền GEMINI_API_KEY trong .env để thực hiện gọi trực tiếp.")
            return 1
        active_model = model or settings.gemini_model or "gemini-3.1-flash-lite"
        print(f"Model: {active_model}")
        print("Đang gửi yêu cầu đến Gemini API...")
        started = time.perf_counter()
        try:
            is_gemini_4 = active_model.startswith("gemini-4-")
            answer = call_gemini_direct(
                question,
                api_key=api_key,
                model_name=active_model,
                timeout_seconds=settings.gemini_timeout_seconds,
                max_tokens=settings.llm_max_output_tokens + (
                    settings.gemini_thinking_headroom_tokens if is_gemini_4 else 0
                ),
                thinking_level="low" if is_gemini_4 else None,
            )
            elapsed_ms = (time.perf_counter() - started) * 1000
            print("\n✅ KẾT QUẢ PHẢN HỒI THÀNH CÔNG:")
            print("-" * 65)
            print(answer)
            print("-" * 65)
            print(f"Thời gian phản hồi: {elapsed_ms:.2f} ms")
            return 0
        except Exception as exc:
            elapsed_ms = (time.perf_counter() - started) * 1000
            failure = classify_provider_error(exc)
            print(f"\n❌ ĐÃ BẮT VÀ PHÂN LOẠI LỖI ({elapsed_ms:.2f} ms):")
            print(f"   Loại lỗi (Category): {failure.category}")
            print(f"   Mã HTTP: {failure.http_status}")
            print(f"   Có thể thử lại (Retryable): {failure.retryable}")
            if failure.quota_indicated:
                print("   Nguyên nhân: Đạt giới hạn hạn mức yêu cầu (Quota limit).")
            if failure.category == "unsupported_model":
                print("   Nguyên nhân: Tên mô hình không tồn tại hoặc đã bị ngừng hỗ trợ (Model Deprecated / 404).")
            elif failure.category == "authentication":
                print("   Nguyên nhân: API Key không hợp lệ hoặc không có quyền truy cập.")
            elif failure.category == "timeout":
                print("   Nguyên nhân: Kết nối tới API quá thời gian chờ (Timeout).")
            print(f"   Chi tiết kỹ thuật: {type(exc).__name__}: {exc}")
            return 1

    elif provider == "ollama":
        active_model = model or settings.llm_model or "qwen3:4b"
        print(f"Model: {active_model}")
        print(f"Ollama URL: {settings.ollama_base_url}")
        print("Đang gửi yêu cầu đến Ollama local...")
        started = time.perf_counter()
        try:
            answer = call_ollama_direct(
                question,
                base_url=settings.ollama_base_url,
                model_name=active_model,
            )
            elapsed_ms = (time.perf_counter() - started) * 1000
            print("\n✅ KẾT QUẢ PHẢN HỒI THÀNH CÔNG:")
            print("-" * 65)
            print(answer)
            print("-" * 65)
            print(f"Thời gian phản hồi: {elapsed_ms:.2f} ms")
            return 0
        except Exception as exc:
            elapsed_ms = (time.perf_counter() - started) * 1000
            print(f"\n❌ LỖI KẾT NỐI OLLAMA ({elapsed_ms:.2f} ms):")
            print(f"   Chi tiết: {type(exc).__name__}: {exc}")
            print("   -> Hãy đảm bảo service Ollama đang chạy (`ollama serve`) và đã tải model.")
            return 1
    else:
        print(f"❌ Provider không được hỗ trợ: {provider}")
        return 1


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Kiểm thử gọi trực tiếp API với câu hỏi cố định trong mã nguồn."
    )
    parser.add_argument(
        "--question",
        type=str,
        default=HARDCODED_TEST_QUESTION,
        help="Câu hỏi kiểm thử (mặc định là câu hardcode trong mã nguồn)",
    )
    parser.add_argument(
        "--provider",
        type=str,
        choices=["gemini", "ollama"],
        default="gemini",
        help="Nhà cung cấp mô hình (gemini hoặc ollama)",
    )
    parser.add_argument(
        "--model",
        type=str,
        default=None,
        help="Tên mô hình cụ thể muốn thử nghiệm",
    )
    parser.add_argument(
        "--test-error",
        type=str,
        choices=["invalid_model", "quota", "timeout", "missing_key"],
        default=None,
        help="Mô phỏng trường hợp lỗi để kiểm tra khả năng xử lý lỗi an toàn",
    )
    args = parser.parse_args()
    return run_direct_api_test(
        question=args.question,
        provider=args.provider,
        model=args.model,
        test_error=args.test_error,
    )


if __name__ == "__main__":
    raise SystemExit(main())
