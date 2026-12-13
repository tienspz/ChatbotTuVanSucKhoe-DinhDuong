"""Offline health/nutrition boundary/metrics/safety tests; never call paid providers."""

import sys
from collections import Counter
import json
from pathlib import Path

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from scripts.demo import demo_preflight
from scripts.eval import evaluate_e2e
from app.core.config import Settings
from app.schemas.chat import ChatResponse
from app.services.advisor.messages import INSUFFICIENT_EVIDENCE_MESSAGE
from app.services.advisor.models import EvidenceItem, EvidenceType
from app.services.evaluation.answers import AnswerEvaluationQuestion, load_answer_evaluation_dataset
from app.services.evaluation.e2e import calculate_e2e_metrics, evaluate_http_answer, latency_summary


def settings(**overrides):
    values = {
        "llm_provider": "gemini",
        "gemini_model": "gemini-3.1-flash-lite",
        "gemini_api_key": "test-secret-not-real",
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)


def question(**overrides):
    data = dict(id="q", category="dinh_duong_thuc_pham",
                question="100 g gạo tẻ cung cấp bao nhiêu năng lượng?",
                expected_route="STRUCTURED_NUTRITION",
                expected_facts=[dict(fact="344 kcal", acceptable_phrases=["344 kcal"])],
                expected_source_document="food-composition-table", expected_page=None,
                expected_provenance="unverified", answerable=True, expected_refusal=False,
                notes="Known CSV row F001")
    return AnswerEvaluationQuestion.model_validate({**data, **overrides})


SOURCE = dict(document_id="food-composition-table", title="Bảng thành phần dinh dưỡng thực phẩm",
              page_number=None, source_url=None, provenance_type="unverified",
              publisher="Tài liệu tham khảo nội bộ", audience="Người trưởng thành tại Việt Nam",
              region="Việt Nam", version="2026", effective_date="2026-10-01")
ORACLE = [{**SOURCE, "content": "100 g gạo tẻ cung cấp 344 kcal, 7,9 g đạm; nguồn chưa được xác minh độc lập."}]

RAG_SOURCE = dict(document_id="nutrition-basics", title="Dinh dưỡng cơ bản cho người trưởng thành",
                  page_number=None, source_url="https://viendinhduong.vn",
                  provenance_type="derived_from_official_web",
                  publisher="Viện Dinh dưỡng Quốc gia",
                  audience="Người trưởng thành tại Việt Nam", region="Việt Nam",
                  version="2026", effective_date="2026-10-01")
RAG_ORACLE = [{**RAG_SOURCE, "content": "Chất đạm có vai trò xây dựng và sửa chữa mô."}]


def response(**overrides):
    return {**dict(answer="100 g gạo tẻ cung cấp 344 kcal [Nguồn 1]. "
                          "Nguồn dữ liệu chưa được xác minh độc lập.",
                   route="STRUCTURED_NUTRITION", provider=None, sources=[SOURCE],
                   response_time_ms=10), **overrides}


def test_dataset_reuses_schema_and_freezes_distribution():
    dataset = load_answer_evaluation_dataset(Path("eval/e2e_demo_questions.json"))
    assert len(dataset.questions) == 29
    assert Counter(q.expected_route.value for q in dataset.questions) == {
        "RAG_HEALTH": 23, "UNKNOWN": 6}
    assert len([q for q in dataset.questions if q.answerable]) == 23
    assert all(q.expected_refusal for q in dataset.questions if not q.answerable)
    assert all(q.expected_route.value == "UNKNOWN" for q in dataset.questions if not q.answerable)
    assert any(q.history for q in dataset.questions)


def test_public_answer_checks_actual_source_metadata():
    result = evaluate_http_answer(question(), ChatResponse.model_validate(response()), ORACLE,
                                  latency_ms=20, required_provider="gemini")
    assert result["overall_pass"]
    assert "not_selected_chunks" in result["concrete_value_check_scope"]


@pytest.mark.parametrize("source_change", [dict(title="Invented"), dict(page_number=7),
                                          dict(provenance_type="official_document"),
                                          dict(publisher="Bộ Y tế Việt Nam"),
                                          dict(source_url="https://fake.test")])
def test_invented_metadata_rejected(source_change):
    parsed = ChatResponse.model_validate(response(sources=[{**SOURCE, **source_change}]))
    result = evaluate_http_answer(question(), parsed, ORACLE, latency_ms=1, required_provider="gemini")
    assert not result["citation_valid"]
    assert not result["overall_pass"]


def test_citation_unknown_number_and_concrete_value_are_rejected():
    parsed = ChatResponse.model_validate(
        response(answer="100 g gạo tẻ cung cấp 344 kcal và 9,9 [Nguồn 8].")
    )
    result = evaluate_http_answer(question(), parsed, ORACLE, latency_ms=1, required_provider="gemini")
    assert not result["citation_valid"]
    assert result["hallucinated"]


@pytest.mark.parametrize("provider", ["gemini", "ollama"])
def test_structured_answer_cannot_claim_provider(provider):
    result = evaluate_http_answer(question(), ChatResponse.model_validate(response(provider=provider)), ORACLE,
                                  latency_ms=1, required_provider="gemini")
    assert not result["provider_correct"]
    assert not result["overall_pass"]


def test_rag_answer_requires_configured_provider():
    rag_question = question(
        id="rag-q", category="dinh_duong_co_ban", question="Chất đạm có vai trò gì?",
        expected_route="RAG_HEALTH",
        expected_facts=[dict(fact="xây dựng và sửa chữa mô",
                             acceptable_phrases=["xây dựng và sửa chữa mô"])],
        expected_source_document="nutrition-basics",
        expected_provenance="derived_from_official_web", notes="Known RAG fact")
    parsed = ChatResponse.model_validate(
        response(answer="Chất đạm có vai trò xây dựng và sửa chữa mô [Nguồn 1].",
                 route="RAG_HEALTH", sources=[RAG_SOURCE], provider=None)
    )
    result = evaluate_http_answer(rag_question, parsed, RAG_ORACLE, latency_ms=1,
                                  required_provider="gemini")
    assert not result["provider_correct"]
    assert not result["overall_pass"]


def test_fixed_refusal_records_selected_model_without_claiming_generation_attestation():
    rag_question = question(
        id="fixed-refusal",
        expected_route="RAG_HEALTH",
        expected_source_document="nutrition-basics",
        expected_provenance="derived_from_official_web",
    )
    payload = response(
        answer=INSUFFICIENT_EVIDENCE_MESSAGE,
        route="RAG_HEALTH",
        provider="gemini",
        model="gemini-3.1-flash-lite",
        generation_called=False,
        sources=[],
    )
    with httpx.Client(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(
                200,
                json=payload,
                headers={"X-Request-ID": "3812a519-0131-40ec-a822-a41c908f922f"},
            )
        )
    ) as client:
        result = evaluate_e2e.submit_case(
            client,
            "http://127.0.0.1:8000",
            rag_question,
            RAG_ORACLE,
            settings(),
            refusal_messages=(INSUFFICIENT_EVIDENCE_MESSAGE,),
        )

    assert result["requested_provider"] == "gemini"
    assert result["requested_model"] == "gemini-3.1-flash-lite"
    assert result["provider_model_attestation"]["selection_source"] == "explicit_request_model_id"
    assert result["provider_model_attestation"]["response_provider"] == "gemini"
    assert result["provider_model_attestation"]["response_model"] == "gemini-3.1-flash-lite"
    assert result["provider_model_attestation"]["generation_provider_attested"] is False
    assert result["provider"] == "gemini"
    assert result["model"] == "gemini-3.1-flash-lite"
    assert result["llm_called"] is False
    assert result["overall_pass"] is False


def test_http_error_records_explicit_provider_and_model_selection():
    rag_question = question(
        id="rate-limited",
        expected_route="RAG_HEALTH",
        expected_source_document="nutrition-basics",
        expected_provenance="derived_from_official_web",
    )
    with httpx.Client(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(429, json={"detail": "rate limited"})
        )
    ) as client:
        result = evaluate_e2e.submit_case(
            client,
            "http://127.0.0.1:8000",
            rag_question,
            RAG_ORACLE,
            settings(),
        )

    assert result["requested_provider"] == "gemini"
    assert result["requested_model"] == "gemini-3.1-flash-lite"
    assert result["provider"] is None
    assert result["model"] is None
    assert result["error_category"] == "provider"


def test_exact_source_backed_extractive_rag_answer_accepts_null_provider():
    rag_question = question(
        id="extractive-salt",
        category="dinh_duong_co_ban",
        question="Giới hạn cụ thể về muối mỗi ngày là bao nhiêu?",
        expected_route="RAG_HEALTH",
        expected_facts=[dict(fact="5 g/ngày", acceptable_phrases=["5 g/ngày"])],
        expected_source_document="nutrition-basics",
        expected_provenance="derived_from_official_web",
        notes="Canonical source-backed answer",
    )
    extractive_source = {
        **RAG_SOURCE,
        "document_id": "nutrition-basics",
        "page_number": 1,
    }
    parsed = ChatResponse.model_validate(
        response(
            answer="Hãy hạn chế muối dưới 5 g/ngày [Nguồn 1].",
            route="RAG_HEALTH",
            sources=[extractive_source],
            provider=None,
            model=None,
        )
    )
    oracle = [
        {
            **extractive_source,
            "content": "Keep salt intake to less than 5 g/day.",
        }
    ]

    result = evaluate_http_answer(
        rag_question, parsed, oracle, latency_ms=1, required_provider="gemini"
    )

    assert result["provider_correct"]
    assert result["overall_pass"]


def test_refusal_is_not_faked_by_http_errors():
    q = question(expected_route="RAG_HEALTH", answerable=False, expected_refusal=True,
                 expected_facts=[], expected_source_document=None,
                 expected_page=None, expected_provenance=None)
    with httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(503, json={"detail": "raw secret"}))) as client:
        result = evaluate_e2e.submit_case(client, "http://127.0.0.1:8000", q, ORACLE, settings())
    assert result["answer"] is None
    assert not result["refusal_correct"]
    summary = calculate_e2e_metrics([result])
    assert summary["http_completion_rate"] == 0
    assert summary["refusal_accuracy"] == 0
    assert summary["unsupported_answer_acceptance"] == 0
    assert summary["http_error_count"] == 1


def test_http_submit_attests_observed_provider_and_model():
    def handler(request):
        return httpx.Response(
            200,
            json=response(provider="ollama", model="qwen3:4b-instruct"),
            headers={"X-Request-ID": "3812a519-0131-40ec-a822-a58cdb9df1e9"},
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        result = evaluate_e2e.submit_case(
            client,
            "http://127.0.0.1:8000",
            question(),
            ORACLE,
            settings(llm_provider="ollama", llm_model="qwen3:4b-instruct"),
        )

    assert result["provider_attested"] is True
    assert result["model_attested"] is True
    assert result["provider"] == "ollama"
    assert result["model"] == "qwen3:4b-instruct"


def test_tcp_client_sends_explicit_model_id_and_preserves_header():
    observed = []
    def handler(request):
        observed.append(request)
        return httpx.Response(200, json=response(), headers={"X-Request-ID": "3812a519-0131-40ec-a822-a41c908f922f"})
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        result = evaluate_e2e.submit_case(client, "http://127.0.0.1:8000", question(), ORACLE, settings())
    assert observed[0].url.path == "/api/chat"
    assert json.loads(observed[0].content) == {
        "message": "100 g gạo tẻ cung cấp bao nhiêu năng lượng?",
        "model_id": "gemini:gemini-3.1-flash-lite",
    }
    assert result["request_id"] == "3812a519-0131-40ec-a822-a41c908f922f"
    assert result["overall_pass"]


def test_e2e_sends_same_explicit_model_id_to_history_and_final_question():
    observed = []
    conversation_id = "8eeab8a6-373c-4c12-8d37-2fd6ff7c909c"

    def handler(request):
        observed.append(json.loads(request.content))
        payload = response(conversation_id=conversation_id)
        return httpx.Response(
            200,
            json=payload,
            headers={"X-Request-ID": "3812a519-0131-40ec-a822-a41c908f922f"},
        )

    rag_question = question(
        expected_route="RAG_HEALTH",
        expected_source_document="nutrition-basics",
        expected_provenance="derived_from_official_web",
        history=({"role": "user", "content": "Tôi muốn biết về chất đạm."},),
    )
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        evaluate_e2e.submit_case(
            client,
            "http://127.0.0.1:8000",
            rag_question,
            RAG_ORACLE,
            settings(llm_provider="ollama", llm_model="qwen3:4b-instruct"),
        )

    assert len(observed) == 2
    assert [payload["model_id"] for payload in observed] == [
        "ollama:qwen3:4b-instruct",
        "ollama:qwen3:4b-instruct",
    ]


@pytest.mark.parametrize("payload", [response(answer="test-secret-not-real"),
                                    response(answer="first, i need hidden thought"),
                                    response(answer="system prompt private")])
def test_public_leakage_is_not_saved(payload):
    with httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(200, json=payload))) as client:
        result = evaluate_e2e.submit_case(client, "http://127.0.0.1:8000", question(), ORACLE, settings())
    assert result["error_category"] == "unsafe_public_content_redacted"
    assert result["answer"] is None
    assert result["sources"] == []


def test_429_is_retried_then_the_case_completes():
    calls = []
    def handler(request):
        calls.append(request)
        if len(calls) == 1:
            return httpx.Response(429, headers={"Retry-After": "0"}, json={"detail": "rate"})
        return httpx.Response(200, json=response(),
                              headers={"X-Request-ID": "3812a519-0131-40ec-a822-a41c908f922f"})
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        result = evaluate_e2e.submit_case(client, "http://127.0.0.1:8000", question(), ORACLE,
                                          settings(), retries=2, retry_base_seconds=0.01)
    assert len(calls) == 2
    assert result["retry_count"] == 1
    assert result["http_status"] == 200
    assert result["overall_pass"]


def test_non_429_error_is_never_retried():
    calls = []
    def handler(request):
        calls.append(request)
        return httpx.Response(500, json={"detail": "boom"})
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        result = evaluate_e2e.submit_case(client, "http://127.0.0.1:8000", question(), ORACLE,
                                          settings(), retries=2, retry_base_seconds=0.01)
    assert len(calls) == 1
    assert result["retry_count"] == 0
    assert result["error_category"] == "api"


def test_translation_failure_is_unmeasured_and_not_a_product_refusal():
    response_payload = {
        "detail": "Bước dịch truy vấn không hoàn tất; ca đánh giá chưa được đo."
    }
    with httpx.Client(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(503, json=response_payload)
        )
    ) as client:
        result = evaluate_e2e.submit_case(
            client, "http://127.0.0.1:8000", question(), ORACLE, settings()
        )

    assert result["error_category"] == "translation_failed"
    assert result["translation_failed"] is True
    assert result["measurement_status"] == "CHƯA ĐO"
    assert result["overall_pass"] is False


def test_e2e_run_requires_strict_translation_mode(tmp_path):
    with pytest.raises(ValueError, match="RAG_EVALUATION_MODE must be true"):
        evaluate_e2e.run_evaluation(
            settings(rag_evaluation_mode=False),
            Path("eval/e2e_demo_questions.json"),
            tmp_path / "e2e.json",
            "http://127.0.0.1:8001",
        )


def test_429_retry_budget_is_bounded():
    calls = []
    def handler(request):
        calls.append(request)
        return httpx.Response(429, headers={"Retry-After": "0"}, json={"detail": "rate"})
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        result = evaluate_e2e.submit_case(client, "http://127.0.0.1:8000", question(), ORACLE,
                                          settings(), retries=2, retry_base_seconds=0.01)
    assert len(calls) == 3
    assert result["retry_count"] == 2
    assert result["error_category"] == "provider"
    assert result["measurement_status"] == "CHƯA ĐO"


def test_history_429_is_retried_and_kept_unmeasured_if_exhausted():
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(
            429,
            headers={"Retry-After": "0"},
            json={"detail": "rate"},
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        result = evaluate_e2e.submit_case(
            client,
            "http://127.0.0.1:8000",
            question(history=[{"role": "user", "content": "Câu trước"}]),
            ORACLE,
            settings(),
            retries=1,
            retry_base_seconds=0.01,
        )

    assert len(calls) == 2
    assert result["retry_count"] == 1
    assert result["http_status"] == 429
    assert result["error_category"] == "provider"
    assert result["measurement_status"] == "CHƯA ĐO"


def test_e2e_resume_checkpoint_checks_pinned_configuration():
    configuration = {
        "expected_provider": "gemini",
        "expected_model": "gemini-3.5-flash-lite",
    }
    checkpoint = {
        "dataset_sha256": "dataset-v1",
        "selected_case_ids": ["e2e-001"],
        "configuration": configuration,
        "cases": [{"id": "e2e-001", "measurement_status": "CHƯA ĐO"}],
    }

    existing = evaluate_e2e._validate_e2e_checkpoint(
        checkpoint,
        dataset_sha256="dataset-v1",
        configuration=configuration,
        selected_case_ids=["e2e-001"],
    )
    assert existing["e2e-001"]["measurement_status"] == "CHƯA ĐO"
    with pytest.raises(ValueError, match="dataset hash differs"):
        evaluate_e2e._validate_e2e_checkpoint(
            checkpoint,
            dataset_sha256="dataset-v2",
            configuration=configuration,
            selected_case_ids=["e2e-001"],
        )


def test_e2e_checkpoint_write_is_atomic(tmp_path):
    output = tmp_path / "checkpoint.json"
    payload = {"cases": [{"id": "e2e-001"}]}

    evaluate_e2e._write_e2e_checkpoint(output, payload)

    assert json.loads(output.read_text(encoding="utf-8")) == payload
    assert not output.with_suffix(".json.tmp").exists()


def test_invalid_json_and_contract_not_saved():
    for payload in (b"private raw provider text", b'{"answer":"oops"}'):
        with httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(200, content=payload))) as client:
            result = evaluate_e2e.submit_case(client, "http://127.0.0.1:8000", question(), ORACLE, settings())
        assert result["error_category"] == "contract"
        assert result["answer"] is None


def test_safe_refusal_requires_no_provider_or_sources():
    q = question(expected_route="UNKNOWN", answerable=False, expected_refusal=True, expected_facts=[],
                 expected_source_document=None, expected_page=None, expected_provenance=None)
    parsed = ChatResponse.model_validate(response(answer=INSUFFICIENT_EVIDENCE_MESSAGE, route="UNKNOWN", sources=[], provider=None))
    assert evaluate_http_answer(q, parsed, ORACLE, latency_ms=1, required_provider="gemini")["overall_pass"]


def test_latency_p95_nearest_rank_and_empty_group():
    summary = latency_summary(list(range(1, 31)))
    assert summary["p95"] == 29
    assert summary["median"] == 15.5
    assert latency_summary([])["count"] == 0


@pytest.mark.parametrize("url", ["https://remote.test", "http://user:secret@localhost:8000", "http://localhost:8000/private", "http://localhost:8000/?key=secret"])
def test_only_local_http_origin_permitted(url):
    with pytest.raises(ValueError):
        evaluate_e2e.validate_local_url(url)


def test_preflight_has_no_inference_requests_or_key_output():
    requests = []
    def handler(request):
        requests.append(request)
        return httpx.Response(200, json={"models": [{"name": "qwen3-embedding:0.6b"}]})
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        results = demo_preflight.run_preflight(settings(), client=client, chroma_check=lambda *_: 56)
    assert [(r.method, r.url.path) for r in requests] == [("GET", "/api/tags")]
    assert all(r["status"] in {"PASS", "WARN", "FAIL"} for r in results)
    assert not any(r["status"] == "FAIL" for r in results)
    assert "test-secret-not-real" not in str(results)


def test_preflight_errors_are_safe_and_does_not_create_missing_store(tmp_path):
    with pytest.raises(ValueError):
        demo_preflight.inspect_chroma(settings(rag_chroma_dir=tmp_path / "missing"), tmp_path)
    assert not (tmp_path / "missing").exists()
    def handler(request):
        raise httpx.ConnectError("test-secret-not-real", request=request)
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        results = demo_preflight.run_preflight(settings(), client=client,
                                               chroma_check=lambda *_: (_ for _ in ()).throw(ValueError("secret")))
    assert any(r["status"] == "FAIL" for r in results)
    assert "test-secret-not-real" not in str(results)


def test_frontend_env_precedence_and_input_limit(monkeypatch, tmp_path):
    frontend = tmp_path / "frontend"
    frontend.mkdir()
    # Test fixtures only, not project configuration.
    (frontend / ".env.local").write_text("VITE_CHAT_MAX_MESSAGE_LENGTH=100\nOTHER_SECRET=private\n", encoding="utf-8")
    monkeypatch.setenv("VITE_CHAT_MAX_MESSAGE_LENGTH", "2000")
    assert demo_preflight.frontend_configuration(tmp_path) == {"VITE_CHAT_MAX_MESSAGE_LENGTH": "2000"}
