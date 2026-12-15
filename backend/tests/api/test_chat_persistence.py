import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

from app.api.dependencies import get_chat_service
from app.core.config import Settings
from app.main import create_app
from app.schemas.chat import ChatResponse
from app.api.routes.chat import _natural_pdf_question
from app.services.advisor.service import HealthAdvisorService, POLICY_RAG_GROUPS
from app.services.advice import IntentRouter, PolicyEnforcer, load_policy
from app.services.application_database import ApplicationDatabase
from app.services.chat import ChatApplicationService
from app.services.routing.models import QueryRoute


class UnexpectedRetrieval:
    def search(self, query, **kwargs):
        raise AssertionError("conversation profile request must not use RAG")


class UnexpectedGeneration:
    def generate(self, *, question, evidence_context):
        raise AssertionError("conversation profile request must not call an LLM")


class FakeChatService:
    def answer(self, message, *, history=(), model_id=None):
        return ChatResponse(
            answer="Đáp án có nguồn [Nguồn 1].",
            route=QueryRoute.RAG_HEALTH,
            provider="ollama",
            model="qwen3:4b-instruct",
            response_time_ms=5,
        )


class HistoryCapturingChatService(FakeChatService):
    def __init__(self):
        self.history = ()

    def answer(self, message, *, history=(), model_id=None):
        self.history = tuple(history)
        return super().answer(message, history=history, model_id=model_id)


@pytest.mark.asyncio
async def test_chat_api_persists_successful_question_and_answer(tmp_path):
    database_path = tmp_path / "chat.sqlite3"
    app = create_app(
        Settings(
            _env_file=None,
            app_env="development",
            warmup_on_startup=False,
            application_database_path=database_path,
        )
    )
    app.dependency_overrides[get_chat_service] = lambda: FakeChatService()

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.post("/api/chat", json={"message": "Câu hỏi"})

    assert response.status_code == 200
    with sqlite3.connect(database_path) as connection:
        row = connection.execute(
            "SELECT request_id, question, answer FROM chat_logs"
        ).fetchone()
    assert row == (
        response.headers["X-Request-ID"],
        "Câu hỏi",
        "Đáp án có nguồn [Nguồn 1].",
    )


@pytest.mark.asyncio
async def test_chat_api_returns_service_unavailable_if_logging_fails(tmp_path):
    database_path = tmp_path / "not-a-database"
    database_path.mkdir()
    app = create_app(
        Settings(
            _env_file=None,
            app_env="development",
            warmup_on_startup=False,
            application_database_path=database_path,
        )
    )
    app.dependency_overrides[get_chat_service] = lambda: FakeChatService()

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.post("/api/chat", json={"message": "Câu hỏi"})

    assert response.status_code == 503
    assert response.json() == {
        "detail": "Không thể lưu nhật ký hỏi–đáp cục bộ. Vui lòng thử lại sau."
    }


@pytest.mark.asyncio
async def test_chat_api_rolls_back_conversation_when_chat_log_write_fails(tmp_path):
    database_path = tmp_path / "chat.sqlite3"
    database = ApplicationDatabase(database_path)
    assert database.list_conversations() == ()
    with sqlite3.connect(database_path) as connection:
        connection.execute(
            """
            CREATE TRIGGER reject_chat_log BEFORE INSERT ON chat_logs
            BEGIN
                SELECT RAISE(ABORT, 'simulated log failure');
            END
            """
        )

    app = create_app(
        Settings(
            _env_file=None,
            app_env="development",
            warmup_on_startup=False,
            application_database_path=database_path,
        )
    )
    app.dependency_overrides[get_chat_service] = lambda: FakeChatService()

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.post("/api/chat", json={"message": "Câu hỏi"})

    assert response.status_code == 503
    with sqlite3.connect(database_path) as connection:
        counts = {
            table: connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            for table in ("conversations", "conversation_messages", "chat_logs")
        }
    assert counts == {
        "conversations": 0,
        "conversation_messages": 0,
        "chat_logs": 0,
    }
    with sqlite3.connect(database_path) as connection:
        connection.execute("DROP TRIGGER reject_chat_log")

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        retry = await client.post("/api/chat", json={"message": "Câu hỏi"})

    assert retry.status_code == 200
    with sqlite3.connect(database_path) as connection:
        counts = {
            table: connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            for table in ("conversations", "conversation_messages", "chat_logs")
        }
    assert counts == {
        "conversations": 1,
        "conversation_messages": 2,
        "chat_logs": 1,
    }


@pytest.mark.asyncio
async def test_chat_api_rejects_conversation_history(tmp_path):
    app = create_app(
        Settings(
            _env_file=None,
            app_env="development",
            warmup_on_startup=False,
            application_database_path=tmp_path / "chat.sqlite3",
        )
    )
    app.dependency_overrides[get_chat_service] = lambda: FakeChatService()

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.post(
            "/api/chat",
            json={
                "message": "Vậy còn chuối tiêu?",
                "history": [{"role": "user", "content": "Câu trước"}],
            },
        )

    assert response.status_code == 422


@pytest.mark.asyncio
async def test_chat_api_includes_stored_summary_in_conversation_context(tmp_path):
    database_path = tmp_path / "chat.sqlite3"
    database = ApplicationDatabase(database_path)
    conversation = database.create_conversation()
    database.update_conversation_summary(
        conversation.id,
        "Thông tin người dùng đã cung cấp: Mai dị ứng đậu phộng.",
        upto_message_id=None,
    )
    service = HistoryCapturingChatService()
    app = create_app(
        Settings(
            _env_file=None,
            app_env="development",
            warmup_on_startup=False,
            application_database_path=database_path,
        )
    )
    app.dependency_overrides[get_chat_service] = lambda: service

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.post(
            "/api/chat",
            json={
                "message": "Mai dị ứng với gì?",
                "conversation_id": str(conversation.id),
            },
        )

    assert response.status_code == 200
    assert any(
        "Mai dị ứng đậu phộng" in item["content"] for item in service.history
    )


@pytest.mark.asyncio
async def test_profile_memory_request_and_followup_use_saved_conversation_context(
    tmp_path,
):
    settings = Settings(
        _env_file=None,
        app_env="development",
        warmup_on_startup=False,
        application_database_path=tmp_path / "chat.sqlite3",
    )
    policy = load_policy(settings.advice_policy_path)
    service = ChatApplicationService(settings)
    service.advisor = HealthAdvisorService(
        structured_query_service=None,
        retrieval_service=UnexpectedRetrieval(),
        answer_generator=UnexpectedGeneration(),
        policy_enforcer=PolicyEnforcer(policy, router=IntentRouter(policy)),
    )
    app = create_app(settings)
    app.dependency_overrides[get_chat_service] = lambda: service
    profile_message = (
        "Hồ sơ của Lan: 42 tuổi, dị ứng cua, ăn chay, đi bộ vào thứ Hai "
        "và thứ Năm. Hãy ghi nhớ trong cuộc trò chuyện này."
    )

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        profile_response = await client.post(
            "/api/chat", json={"message": profile_message}
        )
        conversation_id = profile_response.json()["conversation_id"]
        recalls = []
        for question in (
            "Lan dị ứng với gì?",
            "Lan ăn theo chế độ nào?",
            "Lan thường đi bộ vào những ngày nào?",
            "Lan bao nhiêu tuổi?",
            "Tóm tắt hồ sơ của Lan.",
        ):
            recalls.append(
                await client.post(
                    "/api/chat",
                    json={
                        "message": question,
                        "conversation_id": conversation_id,
                    },
                )
            )

    assert profile_response.status_code == 200
    assert profile_response.json()["answer"] == (
        "Mình sẽ dùng những thông tin bạn vừa chia sẻ làm ngữ cảnh "
        "trong cuộc trò chuyện này."
    )
    assert profile_response.json()["route"] == "CONVERSATION_CONTEXT"
    assert profile_response.json()["generation_called"] is False
    expected_facts = ("cua", "ăn chay", "thứ Hai", "42", "thứ Năm")
    for response, expected_fact in zip(recalls, expected_facts):
        assert response.status_code == 200
        assert response.json()["route"] == "CONVERSATION_CONTEXT"
        assert response.json()["generation_called"] is False
        assert expected_fact in response.json()["answer"]
        assert response.json()["conversation_id"] == conversation_id


@pytest.mark.asyncio
async def test_application_startup_purges_expired_chat_logs(tmp_path):
    database_path = tmp_path / "chat.sqlite3"
    database = ApplicationDatabase(database_path)
    database.record_chat(
        request_id="expired",
        question="Câu hỏi cũ",
        response=ChatResponse(
            answer="Đáp án",
            route=QueryRoute.RAG_HEALTH,
            response_time_ms=1,
        ),
        now=datetime.now(UTC) - timedelta(days=31),
    )
    app = create_app(
        Settings(
            _env_file=None,
            app_env="development",
            warmup_on_startup=False,
            application_database_path=database_path,
        )
    )

    async with app.router.lifespan_context(app):
        pass

    with sqlite3.connect(database_path) as connection:
        count = connection.execute("SELECT COUNT(*) FROM chat_logs").fetchone()[0]
    assert count == 0


@pytest.mark.asyncio
async def test_pdf_suggestions_use_indexed_chroma_metadata(tmp_path, monkeypatch):
    import chromadb
    from chromadb.config import Settings as ChromaSettings

    from app.rag import vectorstore

    collection_name = "chat-suggestions-test"
    monkeypatch.setattr(vectorstore, "CHROMA_DIR", tmp_path / "chroma")
    monkeypatch.setattr(vectorstore, "COLLECTION_NAME", collection_name)
    client = chromadb.PersistentClient(
        path=str(tmp_path / "chroma"),
        settings=ChromaSettings(anonymized_telemetry=False),
    )
    collection = client.create_collection(
        collection_name, embedding_function=None
    )
    collection.add(
        ids=["new-pdf-page-1"],
        embeddings=[[1.0, 0.0]],
        metadatas=[
            {
                "doc_id": "new-pdf",
                "title": "Hướng dẫn an toàn thực phẩm",
                "rel_path": "vi/food/safety.pdf",
                "topic": "food_safety",
                "language": "vi",
                "page_end": 5,
            }
        ],
    )
    app = create_app(
        Settings(
            _env_file=None,
            app_env="test",
            warmup_on_startup=False,
        )
    )

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.get("/api/chat/suggestions")

    assert response.status_code == 200
    assert response.json() == {
        "suggestions": [
            {
                "document_id": "new-pdf",
                "title": "Hướng dẫn an toàn thực phẩm",
                "question": (
                    "Mình cần lưu ý gì khi bảo quản và chế biến thực phẩm an toàn?"
                ),
                "topic": "food_safety",
                "language": "vi",
                "page_count": 5,
            }
        ]
    }
    policy_path = Path(__file__).resolve().parents[3] / "config" / "advice_policy.yaml"
    router = IntentRouter(load_policy(policy_path))
    match = router.classify(response.json()["suggestions"][0]["question"])
    assert any(group in POLICY_RAG_GROUPS for group in match.groups)


@pytest.mark.parametrize(
    ("topic", "title", "expected_phrase"),
    [
        ("diabetes", "Dietary fibre and whole grains in diabetes management", "Chất xơ"),
        ("diabetes", "WHO fact sheet: Diabetes", "tiểu đường"),
        ("food_safety", "MedlinePlus health topic: Food Labeling", "nhãn thực phẩm"),
        ("food_safety", "Food Poisoning Prevention", "ngộ độc"),
        ("general_nutrition", "Eating a balanced diet", "bữa ăn cân bằng"),
        ("general_nutrition", "MedlinePlus health topic: Caffeine", "Caffeine"),
        ("hypertension_cardiovascular", "WHO fact sheet: Sodium reduction", "Giảm muối"),
        ("hypertension_cardiovascular", "MedlinePlus: Cholesterol Levels", "cholesterol"),
        ("hypertension_cardiovascular", "MedlinePlus health topic: Cholesterol Medicines", "thuốc điều trị cholesterol"),
        ("kidney_liver", "Hướng dẫn bệnh thận mạn", "bệnh thận mạn"),
        ("macronutrients", "Dietary protein quality", "chất lượng protein"),
        ("malnutrition_stunting", "WHO fact sheet: Malnutrition", "suy dinh dưỡng"),
        ("maternal_child_nutrition", "Pregnancy and Nutrition", "Khi mang thai"),
        (
            "maternal_child_nutrition",
            "MedlinePlus health topic: Breastfeeding | Benefits of Breastfeeding",
            "giai đoạn cho con bú",
        ),
        ("maternal_child_nutrition", "Hướng dẫn ăn bổ sung", "ăn bổ sung"),
        ("maternal_child_nutrition", "MedlinePlus health topic: Obesity in Children", "trẻ thừa cân"),
        ("micronutrients_supplements", "Dietary Supplement Fact Sheet: Calcium", "canxi"),
        ("micronutrients_supplements", "MedlinePlus health topic: Sodium", "Natri trong chế độ ăn"),
        ("micronutrients_supplements", "MedlinePlus health topic: Antioxidants", "Chất chống oxy hóa"),
        ("obesity_weight", "Weight-Loss Diets", "giảm cân"),
        ("older_adults", "Nutrition for Older Adults", "dinh dưỡng"),
        ("physical_activity", "WHO fact sheet: Physical activity", "vận động"),
        ("unknown", "Uncategorized health document", "bữa ăn hằng ngày"),
    ],
)
def test_pdf_suggestion_questions_are_natural_and_route_to_rag(
    topic, title, expected_phrase
):
    question = _natural_pdf_question(title, topic)

    assert expected_phrase.casefold() in question.casefold()
    assert "tóm tắt" not in question.casefold()
    assert "tài liệu này" not in question.casefold()
    policy_path = Path(__file__).resolve().parents[3] / "config" / "advice_policy.yaml"
    match = IntentRouter(load_policy(policy_path)).classify(question)
    assert any(group in POLICY_RAG_GROUPS for group in match.groups)


@pytest.mark.asyncio
async def test_pdf_suggestions_report_chroma_errors(monkeypatch):
    from app.rag.vectorstore import ChromaCatalogError

    def fail_read():
        raise ChromaCatalogError("private storage path")

    monkeypatch.setattr(
        "app.api.routes.chat.list_indexed_pdf_documents",
        fail_read,
    )
    app = create_app(
        Settings(
            _env_file=None,
            app_env="test",
            warmup_on_startup=False,
        )
    )

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.get("/api/chat/suggestions")

    assert response.status_code == 503
    assert response.json() == {
        "detail": "Không thể tải câu hỏi gợi ý từ danh mục PDF."
    }
