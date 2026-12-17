import asyncio
import concurrent.futures
import json
import threading
import time
from uuid import UUID

import pytest
from httpx import ASGITransport, AsyncClient

from app.api.dependencies import get_chat_service
from app.core.config import Settings
from app.main import create_app
from app.schemas.chat import ChatResponse
from app.services.advisor.errors import (
    AdvisorAuthenticationError, AdvisorError, AdvisorProviderUnavailableError,
    AdvisorRateLimitError, AdvisorRetrievalUnavailableError, AdvisorTimeoutError,
    AdvisorTranslationUnavailableError,
    CitationValidationError,
)
from app.services.advisor.models import AdvisorAnswer, SourceCitation
from app.services.advisor.service import INSUFFICIENT_EVIDENCE_MESSAGE
from app.services.advisor.messages import GENERATION_RECOVERY_MESSAGE
from app.services.chat import (
    ChatApplicationService,
    LazyAnswerGenerator,
    LazyRetrievalService,
)
from app.services.routing.models import QueryRoute


class FakeService:
    def __init__(self, response=None, error=None):
        self.response = response
        self.error = error
        self.messages = []
        self.model_ids = []
        self.threads = []
        self.source_document_ids = []

    def answer(
        self, message, *, history=(), model_id=None, source_document_id=None
    ):
        self.messages.append(message)
        self.model_ids.append(model_id)
        self.source_document_ids.append(source_document_id)
        self.threads.append(threading.get_ident())
        if self.error:
            raise self.error
        return self.response


def app_with(service, **settings):
    application = create_app(Settings(_env_file=None, app_env="test", **settings))
    application.dependency_overrides[get_chat_service] = lambda: service
    return application


@pytest.mark.asyncio
@pytest.mark.parametrize("route", list(QueryRoute))
async def test_success_safe_schema_vietnamese_sources_and_worker_thread(route, caplog):
    source = SourceCitation(document_id="nutrition-guideline", title="Hướng dẫn dinh dưỡng", page_number=7,
                            source_url="https://example.org/nutrition", provenance_type="official_document")
    rag = route == QueryRoute.RAG_HEALTH
    service = FakeService(ChatResponse(answer="100 g chuối tiêu cung cấp 89 kcal [Nguồn 1].", route=route,
                                      sources=(source,), provider="gemini" if rag else None, response_time_ms=2))
    caplog.set_level("INFO", logger="app.api")
    async with AsyncClient(transport=ASGITransport(app=app_with(service)), base_url="http://test") as client:
        response = await client.post("/api/chat", json={"message": "  Câu hỏi dinh dưỡng nhạy cảm  "})
    assert response.status_code == 200
    assert service.messages == ["Câu hỏi dinh dưỡng nhạy cảm"]
    assert service.model_ids == [None]
    assert service.threads[0] != threading.get_ident()
    assert response.json()["sources"][0] == source.model_dump(mode="json")
    assert set(response.json()) == {
        "answer", "route", "sources", "provider", "model", "response_time_ms",
        "generation_called", "policy_group", "risk_level", "disclaimer", "tool_used",
        "conversation_id",
    }
    UUID(response.headers["X-Request-ID"])
    assert "Câu hỏi dinh dưỡng nhạy cảm" not in caplog.text
    for hidden in ["prompt", "evidence_context", "debug", "traceback", "GEMINI_API_KEY"]:
        assert hidden not in response.text


@pytest.mark.asyncio
@pytest.mark.parametrize("payload", [{}, {"message": ""}, {"message": " \t\n"},
    {"message": "a" * 11}, {"message": 42}, {"message": None}, {"message": "\ud800"},
    {"message": "Q", "history": []}, {"message": "Q", "debug": True}])
async def test_invalid_request_never_calls_service(payload):
    service = FakeService()
    async with AsyncClient(transport=ASGITransport(app=app_with(service, chat_max_message_length=10)), base_url="http://test") as client:
        response = await client.post("/api/chat", content=json.dumps(payload).encode("utf-8"), headers={"Content-Type": "application/json"})
    assert response.status_code == 422
    assert service.messages == []
    assert set(response.json()) == {"detail"}
    assert "X-Request-ID" in response.headers


@pytest.mark.asyncio
async def test_chat_forwards_selected_model_to_service():
    service = FakeService(
        response=ChatResponse(
            answer="Đã trả lời.",
            route=QueryRoute.RAG_HEALTH,
            provider="ollama",
            model="qwen3:4b",
            response_time_ms=1,
        )
    )
    async with AsyncClient(
        transport=ASGITransport(app=app_with(service)),
        base_url="http://test",
    ) as client:
        response = await client.post(
            "/api/chat",
            json={"message": "Câu hỏi", "model_id": "ollama:qwen3:4b"},
        )
    assert response.status_code == 200
    assert service.model_ids == ["ollama:qwen3:4b"]
    assert response.json()["model"] == "qwen3:4b"


@pytest.mark.asyncio
async def test_chat_forwards_selected_pdf_document_to_service():
    service = FakeService(
        response=ChatResponse(
            answer="Đã trả lời từ PDF [Nguồn 1].",
            route=QueryRoute.RAG_HEALTH,
            response_time_ms=1,
        )
    )
    async with AsyncClient(
        transport=ASGITransport(app=app_with(service)),
        base_url="http://test",
    ) as client:
        response = await client.post(
            "/api/chat",
            json={
                "message": "Bữa ăn cân bằng có những nhóm thực phẩm nào?",
                "source_document_id": "balanced-diet-pdf",
            },
        )
    assert response.status_code == 200
    assert service.source_document_ids == ["balanced-diet-pdf"]


@pytest.mark.asyncio
async def test_model_catalog_lists_installed_chat_models_and_configured_default(
    monkeypatch,
):
    import httpx
    from pydantic import SecretStr

    def fake_get(url, *, timeout):
        assert url == "http://ollama.test/api/tags"
        assert timeout == 3.0
        return httpx.Response(
            200,
            json={
                "models": [
                    {"name": "qwen3-embedding:0.6b"},
                    {"name": "llama3.2:3b"},
                ]
            },
            request=httpx.Request("GET", url),
        )

    monkeypatch.setattr("app.services.model_catalog.httpx.get", fake_get)
    application = create_app(
        Settings(
            _env_file=None,
            llm_provider="gemini",
            gemini_api_key=SecretStr("not-returned"),
            gemini_model="gemini-test",
            llm_model="qwen3:4b",
            ollama_base_url="http://ollama.test",
        )
    )
    async with AsyncClient(
        transport=ASGITransport(app=application),
        base_url="http://test",
    ) as client:
        response = await client.get("/api/models")

    assert response.status_code == 200
    data = response.json()
    assert data["default_model_id"] == "gemini:gemini-test"
    assert data["models"] == [
        {
            "id": "gemini:gemini-test",
            "name": "Gemini · gemini-test",
            "provider": "gemini",
            "available": True,
            "reason": None,
        },
        {
            "id": "ollama:llama3.2:3b",
            "name": "Ollama · llama3.2:3b",
            "provider": "ollama",
            "available": True,
            "reason": None,
        },
    ]
    assert "not-returned" not in response.text


@pytest.mark.asyncio
@pytest.mark.parametrize("body", [b"{bad json", b'{"message":"\xff"}'])
async def test_invalid_json_or_utf8_is_client_error(body):
    async with AsyncClient(transport=ASGITransport(app=app_with(FakeService())), base_url="http://test") as client:
        response = await client.post("/api/chat", content=body, headers={"Content-Type": "application/json"})
    assert 400 <= response.status_code < 500


@pytest.mark.asyncio
@pytest.mark.parametrize("error,status", [
    (AdvisorProviderUnavailableError("API key secret raw Gemini JSON"), 503),
    (AdvisorAuthenticationError("secret"), 503),
    (AdvisorTimeoutError("secret"), 504), (AdvisorRateLimitError("secret"), 429),
    (AdvisorRetrievalUnavailableError("secret"), 503),
    (AdvisorTranslationUnavailableError("secret"), 503),
    (CitationValidationError("secret"), 502),
    (AdvisorError("secret"), 500), (RuntimeError("secret"), 500),
])
async def test_controlled_errors_never_expose_internals(error, status, caplog):
    caplog.set_level("INFO", logger="app.api")
    async with AsyncClient(transport=ASGITransport(app=app_with(FakeService(error=error))), base_url="http://test") as client:
        response = await client.post("/api/chat", json={"message": "Q"})
    assert response.status_code == status
    assert "secret" not in response.text + caplog.text
    assert type(error).__name__ not in response.text
    assert "Traceback" not in response.text
    assert "X-Request-ID" in response.headers


@pytest.mark.asyncio
async def test_chat_does_not_answer_food_or_bmi_from_structured_data(
    monkeypatch, tmp_path
):
    retrieval_queries = []

    def forbidden(*args, **kwargs):
        raise AssertionError("No evidence was returned, so generation must not run")

    def empty_pdf_search(self, query, **kwargs):
        retrieval_queries.append(query)
        return ()

    monkeypatch.setattr(LazyAnswerGenerator, "generate", forbidden)
    monkeypatch.setattr(LazyRetrievalService, "search", empty_pdf_search)
    database_path = tmp_path / "chat.sqlite3"
    application = create_app(
        Settings(
            _env_file=None,
            app_env="test",
            llm_provider="gemini",
            gemini_api_key=None,
            application_database_path=database_path,
        )
    )
    async with AsyncClient(transport=ASGITransport(app=application), base_url="http://test") as client:
        for question in [
            "100 g gạo tẻ có bao nhiêu kcal?",
            "BMI 22,9 thuộc nhóm nào?",
            "Hôm nay thời tiết thế nào?",
        ]:
            response = await client.post("/api/chat", json={"message": question})
            assert response.status_code == 200
            assert response.json()["route"] not in {
                "STRUCTURED_NUTRITION",
                "STRUCTURED_BMI",
            }
            assert response.json()["provider"] is None
    assert retrieval_queries
    assert not database_path.exists()


@pytest.mark.asyncio
async def test_slow_chat_does_not_block_health():
    started, release = threading.Event(), threading.Event()
    class BlockingService:
        def answer(self, message, *, history=(), model_id=None):
            started.set()
            release.wait(5)
            return ChatResponse(answer="Không hỗ trợ.", route=QueryRoute.UNKNOWN, response_time_ms=1)
    async with AsyncClient(transport=ASGITransport(app=app_with(BlockingService())), base_url="http://test") as client:
        task = asyncio.create_task(client.post("/api/chat", json={"message": "Q"}))
        try:
            assert await asyncio.to_thread(started.wait, 2)
            response = await asyncio.wait_for(client.get("/health"), 1)
            assert response.status_code == 200
        finally:
            release.set()
            await task


def test_chat_requests_do_not_serialize_and_provider_state_is_request_local():
    service = ChatApplicationService(Settings(_env_file=None, llm_provider="ollama"))
    barrier = threading.Barrier(2)

    class FakeGenerator:
        def generate(self, *, question, evidence_context):
            return "Generated answer"

    class ConcurrentAdvisor:
        def answer(self, message, *, history=(), include_debug=False):
            barrier.wait(timeout=2)
            if message == "rag":
                service.generator.generate(question=message, evidence_context="evidence")
            return AdvisorAnswer(
                answer="Answer",
                route=QueryRoute.STRUCTURED_NUTRITION,
                evidence_count=0,
            )

    service.generator.delegate = FakeGenerator()
    service.advisor = ConcurrentAdvisor()

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as executor:
        responses = list(executor.map(service.answer, ("rag", "structured")))

    providers = dict(zip(("rag", "structured"), (item.provider for item in responses)))
    assert providers == {"rag": "ollama", "structured": None}


def test_fixed_refusal_attests_selected_provider_and_model_without_generation():
    settings = Settings(
        _env_file=None,
        llm_provider="gemini",
        gemini_api_key="not-a-real-key",
    )
    service = ChatApplicationService(settings)

    class FixedRefusalAdvisor:
        def answer(self, message, *, history=(), include_debug=False):
            return AdvisorAnswer(
                answer=INSUFFICIENT_EVIDENCE_MESSAGE,
                route=QueryRoute.RAG_HEALTH,
                evidence_count=0,
            )

    service.advisor = FixedRefusalAdvisor()

    result = service.answer(
        "Question requiring evidence.", model_id="gemini:gemini-3.1-flash-lite"
    )

    assert result.provider == "gemini"
    assert result.model == "gemini-3.1-flash-lite"
    assert result.generation_called is False
    assert not service.generator.called


def test_selected_model_configures_generator_and_is_reported(monkeypatch):
    settings = Settings(
        _env_file=None,
        gemini_api_key="test-key",
        gemini_model="gemini-selected",
    )
    service = ChatApplicationService(settings)
    generator_settings = []

    class FakeGenerator:
        def generate(self, *, question, evidence_context):
            return "Generated answer"

    def build_generator(selected_settings):
        generator_settings.append(selected_settings)
        return FakeGenerator()

    class RagAdvisor:
        def answer(self, message, *, history=(), include_debug=False):
            service.generator.generate(question=message, evidence_context="evidence")
            return AdvisorAnswer(
                answer="Generated answer",
                route=QueryRoute.RAG_HEALTH,
                evidence_count=1,
            )

    monkeypatch.setattr("app.services.chat.build_answer_generator", build_generator)
    service.advisor = RagAdvisor()

    response = service.answer(
        "question",
        model_id="gemini:gemini-selected",
    )

    assert len(generator_settings) == 1
    assert generator_settings[0].llm_provider == "gemini"
    assert generator_settings[0].gemini_model == "gemini-selected"
    assert response.provider == "gemini"
    assert response.model == "gemini-selected"


def test_lazy_answer_generator_initializes_once_for_concurrent_requests(monkeypatch):
    initialization_count = 0

    class FakeGenerator:
        def generate(self, *, question, evidence_context):
            return question

    def build_generator(settings):
        nonlocal initialization_count
        initialization_count += 1
        time.sleep(0.02)
        return FakeGenerator()

    monkeypatch.setattr("app.services.chat.build_answer_generator", build_generator)
    generator = LazyAnswerGenerator(Settings(_env_file=None))

    def generate(question):
        generator.reset_call_state()
        return generator.generate(question=question, evidence_context="evidence")

    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as executor:
        answers = list(executor.map(generate, [f"question {index}" for index in range(8)]))

    assert answers == [f"question {index}" for index in range(8)]
    assert initialization_count == 1


def test_lazy_retrieval_initializes_once_for_concurrent_requests(monkeypatch, tmp_path):
    initialization_count = 0
    barrier = threading.Barrier(8)

    class FakeRetrieval:
        def __init__(self, **kwargs):
            nonlocal initialization_count
            initialization_count += 1

        def search(self, query, **kwargs):
            barrier.wait(timeout=2)
            return ()

    monkeypatch.setattr(
        "app.services.chat.RagKnowledgeSearchService", FakeRetrieval
    )

    retrieval = LazyRetrievalService(
        Settings(_env_file=None, rag_chroma_dir=tmp_path)
    )
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as executor:
        results = list(executor.map(retrieval.search, ["query"] * 8))

    assert results == [()] * 8
    assert initialization_count == 1


@pytest.mark.asyncio
async def test_cors_and_openapi_are_usable():
    application = app_with(FakeService())
    async with AsyncClient(transport=ASGITransport(app=application), base_url="http://test") as client:
        good = await client.options("/api/chat", headers={"Origin": "http://localhost:5173",
                                                        "Access-Control-Request-Method": "POST"})
        fallback_port = await client.options(
            "/api/chat",
            headers={
                "Origin": "http://127.0.0.1:5174",
                "Access-Control-Request-Method": "POST",
            },
        )
        bad = await client.options("/api/chat", headers={"Origin": "https://untrusted.example",
                                                       "Access-Control-Request-Method": "POST"})
        schema = (await client.get("/openapi.json")).json()
    assert good.headers["access-control-allow-origin"] == "http://localhost:5173"
    assert fallback_port.headers["access-control-allow-origin"] == "http://127.0.0.1:5174"
    assert "access-control-allow-credentials" not in good.headers
    assert "access-control-allow-origin" not in bad.headers
    endpoint = schema["paths"]["/api/chat"]["post"]
    assert "requestBody" in endpoint
    assert "200" in endpoint["responses"]
    assert "message" in schema["components"]["schemas"]["ChatRequest"]["required"]


@pytest.mark.asyncio
async def test_actual_advisor_rag_validates_and_projects_sources_without_debug():
    from app.services.vector_store.models import VectorSearchResult
    from app.services.advisor.service import HealthAdvisorService
    from app.services.advice.policy import load_policy
    from app.services.advice.enforcer import PolicyEnforcer
    from app.services.advice.router import IntentRouter
    settings = Settings(
        _env_file=None,
        app_env="test",
        llm_provider="gemini",
        gemini_api_key="test-key-for-mocked-generator",
    )
    application = create_app(settings)
    runtime = application.state.chat_service
    class Generator:
        calls = 0
        content = "Chất xơ giúp hỗ trợ tiêu hóa [Nguồn 1]."
        def generate(self, **kwargs):
            self.calls += 1
            assert "[Nguồn 1]" in kwargs["evidence_context"]
            return self.content
    class Retrieval:
        def search(self, query, **kwargs):
            return (VectorSearchResult(chunk_id="test", text="Chất xơ giúp hỗ trợ tiêu hóa và kiểm soát đường huyết.",
                distance=0.1, relevance_score=0.9, metadata={"document_id": "nutrition-guideline",
                "title": "Hướng dẫn dinh dưỡng", "page_number": 7, "provenance_type": "official_document",
                "publisher": "Bộ Y tế Việt Nam", "audience": "Người trưởng thành", "region": "Việt Nam"}),)
    fake = Generator()
    runtime.generator.delegate = fake
    policy = load_policy(settings.advice_policy_path)
    runtime.advisor = HealthAdvisorService(
        structured_query_service=None,
        retrieval_service=Retrieval(), answer_generator=runtime.generator,
        policy_enforcer=PolicyEnforcer(policy, router=IntentRouter(policy)),
    )
    async with AsyncClient(transport=ASGITransport(app=application), base_url="http://test") as client:
        for _ in range(2):
            response = await client.post(
                "/api/chat",
                json={
                    "message": "Chất xơ có tác dụng gì?",
                    "model_id": "gemini:gemini-3.1-flash-lite",
                },
            )
            assert response.status_code == 200, response.text
            assert response.json()["provider"] == "gemini", response.json()
            assert response.json()["sources"][0]["document_id"] == "nutrition-guideline", response.json()
            assert response.json()["sources"][0]["page_number"] == 7
            assert "debug" not in response.json()
        fake.content = "Metadata: document_id=private_prompt [Nguồn 1]."
        rejected = await client.post(
            "/api/chat",
            json={
                "message": "Chất xơ có tác dụng gì?",
                "model_id": "gemini:gemini-3.1-flash-lite",
            },
        )
        assert rejected.status_code == 200
        assert rejected.json()["answer"].startswith(GENERATION_RECOVERY_MESSAGE)
        assert rejected.json()["sources"] == []
        assert "private_prompt" not in rejected.text
    assert fake.calls == 4  # includes one bounded validation-repair attempt


@pytest.mark.asyncio
async def test_missing_local_index_maps_to_safe_503_without_provider(tmp_path, monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("Missing index must not trigger LLM")
    monkeypatch.setattr(LazyAnswerGenerator, "generate", forbidden)
    application = create_app(
        Settings(
            _env_file=None,
            app_env="test",
            rag_chroma_dir=tmp_path / "missing",
        )
    )
    async with AsyncClient(transport=ASGITransport(app=application), base_url="http://test") as client:
        response = await client.post("/api/chat", json={"message": "Chất xơ có tác dụng gì?"})
    assert response.status_code == 503
    assert "missing" not in response.text
